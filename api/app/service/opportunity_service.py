import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import (
    AppointmentStatus,
    Opportunity,
    OpportunityEvent,
    OpportunityStatus,
    Role,
    Stage,
    Task,
    User,
)
from app.model.errors import ConflictError, ForbiddenError, InvalidError, NotFoundError
from app.model.task import REPLY_SLA
from app.repository.appointment_repository import AgendaRow, AppointmentRepository
from app.repository.contact_repository import ContactRepository
from app.repository.opportunity_repository import (
    Card,
    EventRow,
    OpportunityRepository,
    StageTotal,
)
from app.repository.pipeline_repository import PipelineRepository
from app.repository.task_repository import TaskRepository
from app.service.crm_rules import (
    check_can_change,
    describe_edit,
    owner_note,
    stage_for_appointment,
    status_after_move,
)

CARDS_PER_STAGE = 50
# Tarefa criada quando chega uma mensagem de quem já tem uma oportunidade.
REPLY_TITLE = "Responder no WhatsApp"
# Tarefa criada junto com a oportunidade aberta pela tela.
FIRST_CONTACT_TITLE = "Fazer o primeiro contato"


@dataclass(frozen=True)
class BoardColumn:
    stage: Stage
    total: StageTotal
    cards: list[Card]


class OpportunityService:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.opportunities = OpportunityRepository(db, organization_id)
        self.pipelines = PipelineRepository(db, organization_id)
        self.contacts = ContactRepository(db, organization_id)
        self.tasks = TaskRepository(db, organization_id)
        self.appointments = AppointmentRepository(db, organization_id)

    def board(self, pipeline_id: uuid.UUID) -> list[BoardColumn]:
        if not self.pipelines.get(pipeline_id):
            raise NotFoundError("Funil não encontrado")
        totals = self.opportunities.board_totals(pipeline_id)
        cards = self.opportunities.board_cards(pipeline_id, CARDS_PER_STAGE)
        return [
            BoardColumn(
                stage,
                totals.get(stage.id, StageTotal(0, 0)),
                [c for c in cards if c.opportunity.stage_id == stage.id],
            )
            for stage in self.pipelines.stages(pipeline_id)
        ]

    def list(
        self, filters: dict[str, object], *, before: uuid.UUID | None, limit: int
    ) -> "list[Card]":
        cursor = self._card(before).opportunity if before else None
        return self.opportunities.list(filters, before=cursor, limit=limit)

    def view(
        self, opportunity_id: uuid.UUID
    ) -> "tuple[Card, list[EventRow], list[Task], list[AgendaRow]]":
        return (
            self._card(opportunity_id),
            self.opportunities.events(opportunity_id),
            self.tasks.of_opportunity(opportunity_id),
            self.appointments.of_opportunity(opportunity_id),
        )

    def operators(self) -> "list[User]":
        return self.opportunities.operators()

    def create(
        self,
        actor: User,
        *,
        request_id: uuid.UUID,
        contact_id: uuid.UUID,
        pipeline_id: uuid.UUID,
        title: str,
        value_cents: int | None,
    ) -> Card:
        """
        Entra na primeira etapa, com o prazo do primeiro contato já correndo. Criada por um
        operador, já fica com ele. Distribuir depois não renova o prazo.
        """
        if not self.contacts.get(contact_id):
            raise InvalidError("Contato não encontrado", "contact_id")
        first = self.active_stages(pipeline_id)[0]
        opportunity = self.add(
            request_id=request_id,
            contact_id=contact_id,
            pipeline_id=pipeline_id,
            stage_id=first.id,
            owner_id=actor.id if actor.role == Role.OPERATOR else None,
            title=title,
            value_cents=value_cents,
        )
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Esta oportunidade já foi enviada", "request_id") from error
        self.remind(opportunity.id, FIRST_CONTACT_TITLE, opportunity.created_at)
        return self.save(actor, opportunity, "created", to_stage=first.id)

    def add(
        self,
        *,
        request_id: uuid.UUID,
        contact_id: uuid.UUID,
        pipeline_id: uuid.UUID,
        stage_id: uuid.UUID,
        owner_id: uuid.UUID | None,
        title: str,
        value_cents: int | None,
        source: str | None = None,
    ) -> Opportunity:
        """Só prepara a oportunidade: quem chama grava e registra no histórico."""
        now = datetime.now(UTC)
        opportunity = Opportunity(
            id=uuid.uuid4(),
            request_id=request_id,
            organization_id=self.organization_id,
            contact_id=contact_id,
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            owner_id=owner_id,
            title=title,
            value_cents=value_cents,
            source=source,
            status=OpportunityStatus.OPEN,
            created_at=now,
            stage_changed_at=now,
        )
        self.db.add(opportunity)
        return opportunity

    def open_of(self, contact_id: uuid.UUID, pipeline_id: uuid.UUID) -> Opportunity | None:
        return self.opportunities.open_of(contact_id, pipeline_id)

    def was_recorded(self, request_id: uuid.UUID) -> bool:
        return self.opportunities.was_recorded(request_id)

    def edit(
        self, actor: User, opportunity_id: uuid.UUID, *, title: str, value_cents: int | None
    ) -> Card:
        opportunity = self.locked(actor, opportunity_id)
        before = (opportunity.title, opportunity.value_cents)
        opportunity.title, opportunity.value_cents = title, value_cents
        return self.save(
            actor, opportunity, "edited", note=describe_edit(before, (title, value_cents))
        )

    def move(
        self,
        actor: User,
        opportunity_id: uuid.UUID,
        *,
        from_stage_id: uuid.UUID,
        to_stage_id: uuid.UUID,
    ) -> Card:
        opportunity = self.locked(actor, opportunity_id)
        # A tela diz de onde o card saiu: se outra pessoa já o moveu, nada é sobrescrito.
        if opportunity.stage_id != from_stage_id:
            raise ConflictError("Outra pessoa já moveu esta oportunidade. Confira a etapa atual")
        if to_stage_id == from_stage_id:
            return self._card(opportunity_id)
        stages = {s.id: s for s in self.active_stages(opportunity.pipeline_id)}
        target = stages.get(to_stage_id)
        if not target:
            raise InvalidError("Etapa não encontrada neste funil", "to_stage_id")
        self._place(actor, opportunity, target)
        self.db.commit()
        return self._card(opportunity_id)

    def _place(self, actor: User, opportunity: Opportunity, target: Stage) -> None:
        now = datetime.now(UTC)
        origin = opportunity.stage_id
        opportunity.status = status_after_move(opportunity.status, target.won)
        opportunity.closed_at = now if target.won else None
        opportunity.stage_id, opportunity.stage_changed_at = target.id, now
        kind = "won" if target.won else "moved"
        self.record(opportunity.id, kind, actor_id=actor.id, from_stage=origin, to_stage=target.id)

    def follow_appointment(
        self, actor: User, opportunity: Opportunity, before: str | None, after: str
    ) -> None:
        """Leva o card para a etapa da consulta, se o funil tiver uma. Sem commit."""
        pipeline = self.pipelines.get_locked(opportunity.pipeline_id, shared=True)
        stages = self.pipelines.stages(opportunity.pipeline_id)
        current = next((s for s in stages if s.id == opportunity.stage_id), None)
        if not pipeline or not pipeline.active or not current:
            return
        if target := stage_for_appointment(stages, current, before, after):
            self._place(actor, opportunity, target)

    def finish_appointment_tasks(self, actor: User, opportunity_id: uuid.UUID) -> None:
        """A consulta mudou: o que a agenda pediu antes não vale mais. Sem commit."""
        for task in self.tasks.of_opportunity(opportunity_id):
            if task.appointment_id:
                task.done_at, task.done_by = datetime.now(UTC), actor.id

    def lose(self, actor: User, opportunity_id: uuid.UUID, loss_reason_id: uuid.UUID) -> Card:
        """Mantém a etapa em que se perdeu, para mostrar onde o funil vaza."""
        opportunity = self.locked(actor, opportunity_id)
        if opportunity.status != OpportunityStatus.OPEN:
            raise ConflictError("Só uma oportunidade aberta pode ser perdida")
        reason = self.pipelines.loss_reason(loss_reason_id)
        if not reason or not reason.active:
            raise InvalidError("Motivo não encontrado", "loss_reason_id")
        if appointment := self.appointments.upcoming_of(opportunity_id):
            if appointment.starts_at <= datetime.now(UTC):
                raise ConflictError("Registre antes se a pessoa compareceu ou faltou à consulta")
            # Senão o horário do profissional ficaria preso.
            appointment.status = AppointmentStatus.CANCELED
            self.record(
                opportunity_id,
                "appt_canceled",
                actor_id=actor.id,
                appointment_at=appointment.starts_at,
            )
        self.finish_appointment_tasks(actor, opportunity_id)
        opportunity.status = OpportunityStatus.LOST
        opportunity.loss_reason_id = reason.id
        opportunity.closed_at = datetime.now(UTC)
        return self.save(actor, opportunity, "lost", from_stage=opportunity.stage_id)

    def reopen(self, actor: User, opportunity_id: uuid.UUID) -> Card:
        opportunity = self.locked(actor, opportunity_id)
        if opportunity.status != OpportunityStatus.LOST:
            raise ConflictError("Só uma oportunidade perdida pode ser reaberta")
        stages = self.active_stages(opportunity.pipeline_id)
        if opportunity.stage_id not in {s.id for s in stages if not s.won}:
            opportunity.stage_id = stages[0].id  # a etapa antiga foi removida do funil
        opportunity.status = OpportunityStatus.OPEN
        opportunity.loss_reason_id = opportunity.closed_at = None
        opportunity.stage_changed_at = datetime.now(UTC)
        return self.save(actor, opportunity, "reopened", to_stage=opportunity.stage_id)

    def set_owner(self, actor: User, opportunity_id: uuid.UUID, owner_id: uuid.UUID | None) -> Card:
        """A gestão distribui. O operador só pega uma sem dono ou devolve a própria."""
        opportunity = self.locked(actor, opportunity_id, claim=False)
        if actor.role == Role.OPERATOR:
            if owner_id not in (None, actor.id):
                raise ForbiddenError("Só a gestão atribui a outra pessoa")
        elif owner_id and owner_id not in {u.id for u in self.opportunities.operators()}:
            raise InvalidError("Escolha um operador ativo desta clínica", "owner_id")
        before = self._card(opportunity_id)
        if owner_id == opportunity.owner_id:
            return before
        opportunity.owner_id = owner_id
        self.db.flush()
        after = self._card(opportunity_id)
        note = owner_note(before.owner_name, after.owner_name)
        return self.save(actor, opportunity, "owner_changed", note=note)

    def add_note(self, actor: User, opportunity_id: uuid.UUID, text: str) -> Card:
        return self.save(actor, self.locked(actor, opportunity_id), "note", note=text)

    def remind(self, opportunity_id: uuid.UUID, title: str, since: datetime) -> None:
        """
        Só o histórico passaria despercebido: a tarefa aparece no card. O prazo conta de quando
        a pessoa começou a esperar, e insistir não o renova. Sem commit.
        """
        now = datetime.now(UTC)
        if self.tasks.has_automatic(opportunity_id, now + REPLY_SLA):
            return
        self.db.add(
            Task(
                request_id=uuid.uuid4(),
                organization_id=self.organization_id,
                opportunity_id=opportunity_id,
                title=title,
                due_at=min(since, now) + REPLY_SLA,
                created_at=now,
            )
        )

    def finish_reply_tasks(self, actor: User | None, opportunity: Opportunity) -> "list[Task]":
        """
        Falar com a pessoa conclui o aviso de que ela espera um contato. Sem autor quando a
        resposta saiu do celular. Sem commit.
        """
        actor_id = actor.id if actor else None
        waiting = self.tasks.automatic(opportunity.id)
        for task in waiting:
            task.done_at, task.done_by = datetime.now(UTC), actor_id
            self.record(opportunity.id, "task_done", actor_id=actor_id, note=task.title)
        return waiting

    def reopen_reply_tasks(self, actor: User, tasks: "list[Task]") -> None:
        """A resposta não saiu: a pessoa continua esperando. Sem commit."""
        for task in tasks:
            task.done_at = task.done_by = None
            self.record(task.opportunity_id, "task_undone", actor_id=actor.id, note=task.title)

    def _card(self, opportunity_id: uuid.UUID) -> Card:
        card = self.opportunities.card(opportunity_id)
        if not card:
            raise NotFoundError("Oportunidade não encontrada")
        return card

    def locked(self, actor: User, opportunity_id: uuid.UUID, *, claim: bool = True) -> Opportunity:
        """Confere a permissão e trava a oportunidade até o fim da transação."""
        opportunity = self.opportunities.get_locked(opportunity_id)
        if not opportunity:
            raise NotFoundError("Oportunidade não encontrada")
        check_can_change(actor.id, actor.role, opportunity.owner_id)
        # Mexer em uma oportunidade sem dono é assumi-la.
        if claim and actor.role == Role.OPERATOR:
            opportunity.owner_id = actor.id
        return opportunity

    def active_stages(self, pipeline_id: uuid.UUID) -> "list[Stage]":
        pipeline = self.pipelines.get_locked(pipeline_id, shared=True)
        if not pipeline or not pipeline.active:
            raise InvalidError("Funil não encontrado ou desativado", "pipeline_id")
        return self.pipelines.stages(pipeline_id)

    def save(
        self,
        actor: User,
        opportunity: Opportunity,
        kind: str,
        *,
        from_stage: uuid.UUID | None = None,
        to_stage: uuid.UUID | None = None,
        note: str | None = None,
    ) -> Card:
        """Grava a mudança e o registro dela no histórico, juntos."""
        self.record(
            opportunity.id,
            kind,
            actor_id=actor.id,
            from_stage=from_stage,
            to_stage=to_stage,
            note=note,
        )
        self.db.commit()
        return self._card(opportunity.id)

    def record(
        self,
        opportunity_id: uuid.UUID,
        kind: str,
        *,
        actor_id: uuid.UUID | None = None,
        from_stage: uuid.UUID | None = None,
        to_stage: uuid.UUID | None = None,
        note: str | None = None,
        request_id: uuid.UUID | None = None,
        appointment_at: datetime | None = None,
    ) -> None:
        """Acrescenta ao histórico, sem commit. Sem autor, foi uma integração."""
        self.db.flush()
        self.db.add(
            OpportunityEvent(
                organization_id=self.organization_id,
                opportunity_id=opportunity_id,
                actor_id=actor_id,
                kind=kind,
                from_stage_id=from_stage,
                to_stage_id=to_stage,
                note=note,
                request_id=request_id,
                appointment_at=appointment_at,
            )
        )
