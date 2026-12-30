import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.gateway.google import Period
from app.model import (
    UPCOMING,
    Appointment,
    AppointmentStatus,
    Opportunity,
    OpportunityStatus,
    Professional,
    Task,
    User,
)
from app.model.appointment import NO_OVERLAP, ONE_UPCOMING
from app.model.errors import ConflictError, InvalidError, NotFoundError
from app.repository.appointment_repository import AgendaRow, AppointmentRepository
from app.repository.audit_repository import AuditRepository
from app.service.crm_rules import check_transition, confirm_at
from app.service.google_service import GoogleService
from app.service.opportunity_service import OpportunityService

MAX_AGENDA = timedelta(days=45)
AGENDA_LIMIT = 1000
CONFIRM_TITLE = "Ligar para confirmar a consulta"
REBOOK_TITLE = "Remarcar a consulta"
REBOOK_WITHIN = timedelta(hours=1)

_CONFLICTS = {
    NO_OVERLAP: ("O profissional já tem uma consulta nesse horário", "starts_at"),
    ONE_UPCOMING: ("Esta oportunidade já tem uma consulta marcada", None),
}


class AppointmentService:
    """Consultas seguem as permissões da oportunidade e movem o card dela no funil."""

    def __init__(self, db: Session, organization_id: uuid.UUID, google: GoogleService):
        self.db = db
        self.organization_id = organization_id
        self.appointments = AppointmentRepository(db, organization_id)
        self.opportunities = OpportunityService(db, organization_id)
        self.audit = AuditRepository(db)
        self.google = google

    def agenda(self, start: datetime, end: datetime) -> list[AgendaRow]:
        if not timedelta(0) < end - start <= MAX_AGENDA:
            raise InvalidError("Escolha um período de até 45 dias", "end")
        return self.appointments.agenda(start, end, AGENDA_LIMIT)

    def book(
        self,
        actor: User,
        opportunity_id: uuid.UUID,
        *,
        request_id: uuid.UUID,
        professional_id: uuid.UUID,
        starts_at: datetime,
        minutes: int,
    ) -> Appointment:
        ends_at = starts_at + timedelta(minutes=minutes)
        # Antes das travas: uma resposta lenta do Google não pode segurar outras pessoas.
        self.google.ensure_free(professional_id, Period(starts_at, ends_at))
        opportunity = self._change(actor, opportunity_id)
        name = self._check_slot(professional_id, starts_at)
        appointment = Appointment(
            id=uuid.uuid4(),
            request_id=request_id,
            organization_id=self.organization_id,
            opportunity_id=opportunity_id,
            professional_id=professional_id,
            starts_at=starts_at,
            ends_at=ends_at,
            status=AppointmentStatus.SCHEDULED,
            created_at=datetime.now(UTC),
            created_by=actor.id,
        )
        self.db.add(appointment)
        self._flush()
        # Quem marcou falou com a pessoa: ninguém mais está esperando o primeiro contato.
        self.opportunities.finish_reply_tasks(actor, opportunity)
        self._follow(actor, opportunity, appointment, before=None, kind="appt_scheduled", note=name)
        return appointment

    def reschedule(
        self,
        actor: User,
        appointment_id: uuid.UUID,
        *,
        seen_at: datetime,
        professional_id: uuid.UUID,
        starts_at: datetime,
        minutes: int,
    ) -> Appointment:
        """Muda horário ou profissional. A confirmação valia para o horário antigo."""
        ends_at = starts_at + timedelta(minutes=minutes)
        self.google.ensure_free(professional_id, Period(starts_at, ends_at))
        appointment, opportunity = self._locked(actor, appointment_id, seen_at)
        if appointment.status not in UPCOMING:
            raise ConflictError("Esta consulta já foi encerrada. Marque outra")
        wanted = (professional_id, starts_at, ends_at)
        if wanted == (appointment.professional_id, appointment.starts_at, appointment.ends_at):
            return appointment
        if appointment.starts_at <= datetime.now(UTC):
            # Remarcar apagaria uma falta dos indicadores.
            raise ConflictError("Registre antes se a pessoa compareceu ou faltou")
        name = self._check_slot(professional_id, starts_at)
        before = appointment.status
        appointment.professional_id, appointment.starts_at, appointment.ends_at = wanted
        appointment.status = AppointmentStatus.SCHEDULED
        self._flush()
        self._follow(actor, opportunity, appointment, before=before, kind="appt_changed", note=name)
        return appointment

    def set_status(
        self,
        actor: User,
        appointment_id: uuid.UUID,
        *,
        seen_at: datetime,
        status: AppointmentStatus,
    ) -> Appointment:
        appointment, opportunity = self._locked(actor, appointment_id, seen_at)
        before = appointment.status
        if status == before:
            return appointment  # clique repetido, ou outra pessoa fez o mesmo antes
        now = datetime.now(UTC)
        check_transition(before, status, appointment.starts_at, now)
        if status == AppointmentStatus.CANCELED and appointment.starts_at <= now:
            raise ConflictError("Registre se a pessoa compareceu ou faltou")
        appointment.status = status
        self._flush()
        self._follow(actor, opportunity, appointment, before=before, kind=f"appt_{status}")
        return appointment

    def professionals(self) -> list[Professional]:
        return self.appointments.professionals()

    def save_professional(
        self, actor: User, professional_id: uuid.UUID | None, *, name: str, active: bool
    ) -> Professional:
        if professional_id is None:
            professional = Professional(id=uuid.uuid4(), organization_id=self.organization_id)
            self.db.add(professional)
        else:
            found = self.appointments.professional_locked(professional_id)
            if not found:
                raise NotFoundError("Profissional não encontrado")
            professional = found
            if not active and self.appointments.has_upcoming(professional_id):
                raise ConflictError("Remarque ou cancele antes as próximas consultas dele")
        professional.name, professional.active = name, active
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Já existe um profissional com este nome", "name") from error
        self.audit.add("professional.saved", actor_id=actor.id, target_id=professional.id)
        self.db.commit()
        return professional

    def _follow(
        self,
        actor: User,
        opportunity: Opportunity,
        appointment: Appointment,
        *,
        before: str | None,
        kind: str,
        note: str | None = None,
    ) -> None:
        """O que acompanha a mudança: histórico, próxima ação e etapa do card. Faz o commit."""
        self.opportunities.record(
            opportunity.id,
            kind,
            actor_id=actor.id,
            note=note,
            appointment_at=appointment.starts_at,
        )
        upcoming = self.appointments.upcoming_of(opportunity.id)
        if upcoming and upcoming.id != appointment.id:
            # Corrigir o resultado de uma antiga não mexe com a que já está marcada.
            self.db.commit()
            return
        self.opportunities.finish_appointment_tasks(actor, opportunity.id)
        now = datetime.now(UTC)
        if appointment.status == AppointmentStatus.SCHEDULED:
            if due := confirm_at(appointment.starts_at, now):
                self._add_task(actor, appointment, CONFIRM_TITLE, due)
        elif appointment.status in (AppointmentStatus.MISSED, AppointmentStatus.CANCELED):
            self._add_task(actor, appointment, REBOOK_TITLE, now + REBOOK_WITHIN)
        self.opportunities.follow_appointment(actor, opportunity, before, appointment.status)
        self.db.commit()

    def _add_task(self, actor: User, appointment: Appointment, title: str, due: datetime) -> None:
        self.db.add(
            Task(
                request_id=uuid.uuid4(),
                organization_id=self.organization_id,
                opportunity_id=appointment.opportunity_id,
                appointment_id=appointment.id,
                title=title,
                due_at=due,
                created_at=datetime.now(UTC),
                created_by=actor.id,
            )
        )

    def _check_slot(self, professional_id: uuid.UUID, starts_at: datetime) -> str:
        """Devolve o nome do profissional, que fica no histórico."""
        if starts_at <= datetime.now(UTC):
            raise InvalidError("Escolha um horário que ainda não passou", "starts_at")
        professional = self.appointments.professional_locked(professional_id)
        if not professional or not professional.active:
            raise InvalidError("Profissional não encontrado ou desativado", "professional_id")
        return professional.name

    def _flush(self) -> None:
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            constraint = getattr(error.orig, "diag", None)
            message, field = _CONFLICTS.get(
                getattr(constraint, "constraint_name", None) or "",
                ("Esta consulta já foi enviada", "request_id"),
            )
            raise ConflictError(message, field) from error

    def _get(self, appointment_id: uuid.UUID, *, fresh: bool = False) -> Appointment:
        appointment = self.appointments.get(appointment_id, fresh=fresh)
        if not appointment:
            raise NotFoundError("Consulta não encontrada")
        return appointment

    def _locked(
        self, actor: User, appointment_id: uuid.UUID, seen_at: datetime
    ) -> tuple[Appointment, Opportunity]:
        # A trava é a da oportunidade: a consulta é relida depois dela.
        opportunity = self._change(actor, self._get(appointment_id).opportunity_id)
        appointment = self._get(appointment_id, fresh=True)
        # A tela diz qual horário mostrava: ninguém confirma um horário que não viu.
        if appointment.starts_at != seen_at:
            raise ConflictError("Outra pessoa remarcou esta consulta. Confira o novo horário")
        return appointment, opportunity

    def _change(self, actor: User, opportunity_id: uuid.UUID) -> Opportunity:
        opportunity = self.opportunities.locked(actor, opportunity_id)
        if opportunity.status == OpportunityStatus.LOST:
            raise ConflictError("Reabra a oportunidade antes de mexer na consulta")
        return opportunity
