import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import Consent, Contact, LeadSource, Opportunity, Task, User
from app.model.errors import TooManyAttemptsError, UnauthenticatedError
from app.repository.audit_repository import AuditRepository
from app.repository.lead_source_repository import LeadSourceRepository
from app.service.contact_service import ContactService
from app.service.crm_rules import owner_note
from app.service.lead_source_service import check_owners
from app.service.opportunity_service import OpportunityService

LEADS_PER_MINUTE = 120
NO_TITLE = "Interesse não informado"


@dataclass(frozen=True)
class Lead:
    name: str
    phone: str | None
    email: str | None
    title: str | None = None
    value_cents: int | None = None
    consent: Consent = Consent.UNKNOWN
    message: str | None = None


class Outcome(StrEnum):
    CREATED = "created"  # contato e oportunidade novos
    LINKED = "linked"  # oportunidade nova para um contato que já existia
    SKIPPED = "skipped"  # o contato já está em aberto neste funil
    ERROR = "error"


@dataclass(frozen=True)
class RowResult:
    outcome: Outcome
    message: str | None = None


class IntakeService:
    """Entrada de contatos em volume: planilha e sistemas externos.

    Quem já tem uma oportunidade aberta no funil não ganha outra. Por isso, reenviar um lote ou
    importar a mesma planilha duas vezes não duplica nada.
    """

    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id
        self.contacts = ContactService(db, organization_id)
        self.opportunities = OpportunityService(db, organization_id)
        self.sources = LeadSourceRepository(db, organization_id)
        self.audit = AuditRepository(db)

    def import_rows(
        self,
        actor: User,
        *,
        pipeline_id: uuid.UUID,
        source: str,
        rows: list[Lead | str],
        owner_ids: list[uuid.UUID],
    ) -> list[RowResult]:
        """Cada linha é independente. As que chegam como texto já foram recusadas na validação.

        As oportunidades novas são divididas em rodízio, a partir do primeiro responsável.
        """
        self._lock()
        operators = check_owners(self.opportunities.opportunities, owner_ids)
        owners = [operators[owner_id] for owner_id in owner_ids]
        stage = self.opportunities.active_stages(pipeline_id)[0]
        results: list[RowResult] = []
        added = 0
        for row in rows:
            if isinstance(row, str):
                results.append(RowResult(Outcome.ERROR, row))
                continue
            try:
                with self.db.begin_nested():
                    contact, known = self._contact(row, source)
                    if self.opportunities.open_of(contact.id, pipeline_id):
                        results.append(RowResult(Outcome.SKIPPED))
                        continue
                    owner = owners[added % len(owners)] if owners else None
                    self._card(
                        row, contact, pipeline_id, stage.id, source, owner=owner, actor_id=actor.id
                    )
                added += 1
                results.append(RowResult(Outcome.LINKED if known else Outcome.CREATED))
            except IntegrityError:
                # Alguém cadastrou o mesmo telefone na tela neste instante.
                message = "O contato acabou de ser cadastrado. Importe esta linha de novo"
                results.append(RowResult(Outcome.ERROR, message))
        self.audit.add(
            "contact.imported",
            actor_id=actor.id,
            target_id=self.organization_id,
            detail=f"{added} de {len(rows)} linhas",
        )
        self.db.commit()
        return results

    def receive(self, source: LeadSource, lead: Lead, external_id: str | None) -> None:
        """Lead de um sistema externo. Nunca se perde: quem já está no funil gera um aviso."""
        self._lock()
        self._count(source.id)
        request_id = uuid.uuid5(source.id, external_id) if external_id else None
        if request_id and self.opportunities.was_recorded(request_id):
            self.db.commit()
            return
        contact, _known = self._contact(lead, source.name)
        current = self.opportunities.open_of(contact.id, source.pipeline_id)
        if current:
            self.opportunities.record(
                current.id, "lead_returned", note=lead.message or lead.title, request_id=request_id
            )
            self._remind(current, source.name)
        else:
            stage = self.opportunities.active_stages(source.pipeline_id)[0]
            self._card(
                lead,
                contact,
                source.pipeline_id,
                stage.id,
                source.name,
                owner=self._next_owner(source.id),
                request_id=request_id,
            )
        self.audit.add("lead.received", actor_id=None, target_id=source.id)
        self.db.commit()

    def _lock(self) -> None:
        """Uma entrada por vez em cada clínica: o mesmo contato em dois envios não duplica."""
        key = func.hashtextextended(f"intake:{self.organization_id}", 0)
        self.db.execute(select(func.pg_advisory_xact_lock(key)))

    def _count(self, source_id: uuid.UUID) -> None:
        source = self.sources.get_locked(source_id)
        if not source or not source.active:  # desativada enquanto este lead esperava
            raise UnauthenticatedError("Código de integração inválido")
        now = datetime.now(UTC)
        if not source.window_started_at or now - source.window_started_at > timedelta(minutes=1):
            source.window_started_at, source.window_count = now, 0
        if source.window_count >= LEADS_PER_MINUTE:
            raise TooManyAttemptsError("Muitos leads em pouco tempo. Tente de novo em um minuto")
        source.window_count += 1
        source.last_received_at = now

    def _next_owner(self, source_id: uuid.UUID) -> User | None:
        """A vez passa para o próximo. Sem ninguém disponível, o lead entra sem responsável."""
        queue = self.sources.owners(source_id)
        if not queue:
            return None
        turn, user = queue[0]
        turn.last_assigned_at = datetime.now(UTC)
        return user

    def _contact(self, lead: Lead, origin: str) -> tuple[Contact, bool]:
        """O cadastro existente não é alterado, exceto pela autorização de contato."""
        found = self.contacts.find(phone=lead.phone, email=lead.email)
        contact = found or self.contacts.add(name=lead.name, phone=lead.phone, email=lead.email)
        self.contacts.merge_consent(contact, lead.consent, origin)
        self.db.flush()
        return contact, found is not None

    def _card(
        self,
        lead: Lead,
        contact: Contact,
        pipeline_id: uuid.UUID,
        stage_id: uuid.UUID,
        source: str,
        *,
        owner: User | None,
        actor_id: uuid.UUID | None = None,
        request_id: uuid.UUID | None = None,
    ) -> None:
        opportunity = self.opportunities.add(
            request_id=uuid.uuid4(),
            contact_id=contact.id,
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            owner_id=owner.id if owner else None,
            title=lead.title or NO_TITLE,
            value_cents=lead.value_cents,
            source=source,
        )
        self.opportunities.record(
            opportunity.id,
            "created",
            actor_id=actor_id,
            to_stage=stage_id,
            note=lead.message,
            request_id=request_id,
        )
        if owner:
            self.opportunities.record(
                opportunity.id,
                "owner_changed",
                actor_id=actor_id,
                note=owner_note(None, owner.name),
            )

    def _remind(self, opportunity: Opportunity, source: str) -> None:
        """Só o histórico passaria despercebido: a tarefa aparece no card."""
        if self.opportunities.tasks.has_automatic(opportunity.id):
            return
        now = datetime.now(UTC)
        self.db.add(
            Task(
                request_id=uuid.uuid4(),
                organization_id=self.organization_id,
                opportunity_id=opportunity.id,
                title=f"Retornar: novo contato por {source}",
                due_at=now,
                created_at=now,
            )
        )
