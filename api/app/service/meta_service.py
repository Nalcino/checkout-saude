import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy.orm import Session

from app import security
from app.gateway.meta import Meta, MetaLead, Notice, Page, RefusedError
from app.model import LeadSource, User
from app.model.errors import (
    AppError,
    ConflictError,
    InvalidError,
    NotFoundError,
    UnauthenticatedError,
    UnavailableError,
)
from app.repository.audit_repository import AuditRepository
from app.repository.lead_source_repository import LeadSourceRepository
from app.repository.opportunity_repository import OpportunityRepository
from app.service.intake_service import IntakeService
from app.service.lead_source_service import Kind, LeadSourceService, authenticate
from app.service.meta_rules import to_lead

logger = logging.getLogger("app")

NAME = "Facebook e Instagram"
UNREADABLE = "meta.unreadable"
# Cada lead são três consultas à Meta. O que sobrar vem no reenvio dela.
FETCHED_PER_CALL = 20
RECOVERED_PER_CALL = 100
RECOVERY = timedelta(days=7)


class MetaState(StrEnum):
    OFF = "off"  # não configurado neste servidor
    DISCONNECTED = "disconnected"
    CONNECTED = "connected"
    BLOCKED = "blocked"  # a página deixou de enviar os leads
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class MetaStatus:
    state: MetaState
    source: LeadSource | None
    unreadable: int


@dataclass(frozen=True)
class Recovery:
    added: int
    more: bool


class MetaService:
    """A página da clínica no Facebook e os leads dos formulários dela."""

    def __init__(self, db: Session, organization_id: uuid.UUID, gateway: Meta | None):
        self.db = db
        self.organization_id = organization_id
        self.gateway = gateway
        self.sources = LeadSourceRepository(db, organization_id)
        self.opportunities = OpportunityRepository(db, organization_id)
        self.audit = AuditRepository(db)

    # Conexão

    def status(self) -> MetaStatus:
        source = self.sources.page()
        since = datetime.now(UTC) - RECOVERY
        unreadable = self.audit.count(UNREADABLE, source.id, since) if source else 0
        return MetaStatus(self._state(source), source, unreadable)

    def pages(self) -> list[Page]:
        return self._gateway().pages()

    def connect(
        self, actor: User, *, page_id: str, pipeline_id: uuid.UUID, owner_ids: list[uuid.UUID]
    ) -> None:
        gateway = self._gateway()
        page = next((p for p in gateway.pages() if p.id == page_id), None)
        if not page:
            raise InvalidError("Página não encontrada entre as compartilhadas com a ANX", "page_id")
        current = self.sources.page(lock=True)
        if current and current.active and current.page_id != page_id:
            raise ConflictError("Desligue a página atual antes de ligar outra")
        source = LeadSourceService(self.db, self.organization_id).prepare_page(
            name=NAME,
            page_id=page.id,
            page_name=page.name[:200],
            pipeline_id=pipeline_id,
            owner_ids=owner_ids,
        )
        # Antes do commit: se a Meta falhar, nada muda aqui.
        gateway.subscribe(page_id)
        self.audit.add("meta.connected", actor_id=actor.id, target_id=source.id, detail=page_id)
        self.db.commit()

    def disconnect(self, actor: User) -> None:
        """Vale mesmo se a clínica já tirou o acesso: os avisos passam a ser ignorados aqui."""
        source = self._source(lock=True)
        source.active = False
        # Sem o código da página, ela pode ser ligada a outra clínica.
        source.token_hash = security.digest(security.new_token())
        self.audit.add("meta.disconnected", actor_id=actor.id, target_id=source.id)
        self.db.commit()
        try:
            self._gateway().unsubscribe(str(source.page_id))
        except UnavailableError:
            logger.warning("A Meta não confirmou o desligamento de uma página")

    # Entrada

    def receive(self, source: LeadSource, found: MetaLead) -> bool:
        """Grava o lead. Responde se havia como falar com a pessoa."""
        lead = to_lead(found)
        if lead:
            intake = IntakeService(self.db, self.organization_id)
            intake.receive(source, lead, found.id, at=found.at)
            return True
        self.audit.add(UNREADABLE, actor_id=None, target_id=source.id, detail=found.id)
        self.db.commit()
        return False

    def is_known(self, source: LeadSource, lead_id: str) -> bool:
        return self.opportunities.was_recorded(uuid.uuid5(source.id, lead_id)) or self.audit.has(
            UNREADABLE, source.id, lead_id
        )

    def recover(self, actor: User | None) -> Recovery:
        """Busca na Meta os leads recentes que não chegaram, por exemplo com o CRM fora do ar."""
        source = self._source()
        added, more = 0, False
        for found in self._gateway().recent(str(source.page_id), datetime.now(UTC) - RECOVERY):
            if self.is_known(source, found.id):
                continue
            if added == RECOVERED_PER_CALL:
                more = True
                break
            added += self.receive(source, found)
        self.audit.add(
            "meta.recovered",
            actor_id=actor.id if actor else None,
            target_id=source.id,
            detail=f"{added} leads",
        )
        self.db.commit()
        return Recovery(added, more)

    def _state(self, source: LeadSource | None) -> MetaState:
        if not self.gateway:
            return MetaState.OFF
        if not source or not source.active:
            return MetaState.DISCONNECTED
        try:
            active = self.gateway.is_subscribed(str(source.page_id))
        except RefusedError:
            return MetaState.BLOCKED
        except UnavailableError:
            return MetaState.UNAVAILABLE
        return MetaState.CONNECTED if active else MetaState.BLOCKED

    def _source(self, *, lock: bool = False) -> LeadSource:
        source = self.sources.page(lock=lock)
        if not source or not source.active:
            raise NotFoundError("Esta clínica não tem uma página ligada")
        return source

    def _gateway(self) -> Meta:
        if not self.gateway:
            raise UnavailableError("A Meta não está configurada neste servidor")
        return self.gateway


def deliver(db: Session, gateway: Meta, notices: list[Notice]) -> bool:
    """
    Trata os avisos, que misturam páginas de várias clínicas. Falso pede para a Meta reenviar:
    o que já entrou não duplica, e a falha de uma clínica não segura as outras.
    """
    complete, left = True, FETCHED_PER_CALL
    for notice in notices:
        try:
            source = authenticate(db, security.page_code(notice.page_id), Kind.PAGE)
        except UnauthenticatedError:
            continue  # página desligada ou clínica desativada: reenviar não mudaria nada
        service = MetaService(db, source.organization_id, gateway)
        if service.is_known(source, notice.lead_id):
            continue
        if not left:
            complete = False
            continue
        left -= 1
        db.commit()  # não prende uma conexão do banco enquanto a Meta responde
        try:
            service.receive(source, gateway.lead(notice))
        except AppError as error:
            db.rollback()
            complete = False
            logger.warning("Lead da Meta não recebido: %s", type(error).__name__)
    return complete
