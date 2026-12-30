import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.gateway.evolution import (
    Connection,
    ConnectionState,
    Evolution,
    UncertainError,
    UnlicensedError,
)
from app.gateway.evolution_events import Delivery, Received
from app.model import (
    Contact,
    Direction,
    LeadSource,
    Message,
    MessageStatus,
    Opportunity,
    OpportunityStatus,
    User,
)
from app.model.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TooManyAttemptsError,
    UnavailableError,
)
from app.repository.audit_repository import AuditRepository
from app.repository.contact_repository import ContactRepository
from app.repository.lead_source_repository import LeadSourceRepository
from app.repository.message_repository import MessageRepository
from app.service.contact_service import ContactService
from app.service.intake_service import IntakeService
from app.service.lead_source_service import LeadSourceService
from app.service.opportunity_service import OpportunityService
from app.service.whatsapp_rules import blocked_reason, next_status, phone_variants

NAME = "WhatsApp"
RECEIVED_PER_MINUTE = 600
# Contém um uso automatizado da conta de um operador. Ninguém digita tanto assim.
SENT_PER_MINUTE = 30
STATE_TIMEOUT = 3
AUDIT_WINDOW = timedelta(minutes=10)
UNIDENTIFIED = "whatsapp.unidentified"


@dataclass(frozen=True)
class Status:
    connection: Connection
    source: LeadSource | None
    unidentified: int


@dataclass(frozen=True)
class Conversation:
    messages: list[tuple[Message, str | None]]
    more: bool
    blocked: str | None


class WhatsAppService:
    """O número da clínica e as conversas dele. A conexão em si fica na Evolution API."""

    def __init__(self, db: Session, organization_id: uuid.UUID, gateway: Evolution | None):
        self.db = db
        self.organization_id = organization_id
        self.gateway = gateway
        self.sources = LeadSourceRepository(db, organization_id)
        self.messages = MessageRepository(db, organization_id)
        self.contacts = ContactRepository(db, organization_id)
        self.audit = AuditRepository(db)

    # Conexão

    def status(self) -> Status:
        source = self.sources.whatsapp()
        since = datetime.now(UTC) - timedelta(days=7)
        unidentified = self.audit.count(UNIDENTIFIED, source.id, since) if source else 0
        return Status(self._connection(source), source, unidentified)

    def is_up(self) -> bool | None:
        """Se o número está no ar. Vazio quando a clínica não usa o WhatsApp por aqui."""
        source = self.sources.whatsapp()
        if not source or not source.active:
            return None
        if not self.gateway:
            return False
        try:
            # Consultado o tempo todo pelas telas: uma Evolution lenta não pode prender a API.
            state = self.gateway.state(str(source.id), timeout=STATE_TIMEOUT)
        except UnavailableError:
            return False
        return state == ConnectionState.CONNECTED

    def connect(self, actor: User, *, pipeline_id: uuid.UUID, owner_ids: list[uuid.UUID]) -> None:
        """Prepara a conexão. O número só entra quando alguém lê o QR code no celular."""
        gateway = self._gateway()
        source, token = LeadSourceService(self.db, self.organization_id).prepare_whatsapp(
            name=NAME, pipeline_id=pipeline_id, owner_ids=owner_ids
        )
        # Reconectar derrubaria a sessão em uso.
        if gateway.connection(str(source.id)).state == ConnectionState.CONNECTED:
            self.db.rollback()
            raise ConflictError("O WhatsApp desta clínica já está conectado")
        # Antes do commit: se a Evolution falhar, nada muda aqui.
        gateway.create(str(source.id), token)
        self.audit.add("whatsapp.prepared", actor_id=actor.id, target_id=source.id)
        self.db.commit()

    def qr_code(self, actor: User) -> tuple[ConnectionState, str | None]:
        source = self._source()
        state = self._gateway().connection(str(source.id)).state
        if state == ConnectionState.CONNECTED:
            return state, None
        # Quem lê este código passa a controlar o número.
        self._log_once(actor, "whatsapp.qr_viewed", source.id)
        return ConnectionState.WAITING, self._gateway().qr_code(str(source.id))

    def disconnect(self, actor: User) -> None:
        """Encerra a sessão também no celular. As conversas continuam no CRM."""
        source = self._source()
        self._gateway().remove(str(source.id))
        source.active = False
        self.audit.add("whatsapp.disconnected", actor_id=actor.id, target_id=source.id)
        self.db.commit()

    # Entrada

    def receive(self, source: LeadSource, event: Received | Delivery | None) -> None:
        if isinstance(event, Delivery):
            if message := self.messages.by_external(event.external_id):
                self._advance(message, event.status)
        elif event:
            self._receive(source, event)
        self.db.commit()

    def _receive(self, source: LeadSource, event: Received) -> None:
        intake = IntakeService(self.db, self.organization_id)
        intake.lock()
        intake.count(source.id, RECEIVED_PER_MINUTE)
        if known := self.messages.by_external(event.external_id):
            if known.direction == Direction.OUT:  # o que a tela enviou, de volta
                self._advance(known, MessageStatus.SENT)
            return
        contact = self._find(event.phone)
        if event.from_clinic:
            # Escrita no celular. Sem cadastro, pode ser um fornecedor ou alguém da família.
            if contact:
                self._add(contact, event, Direction.OUT, MessageStatus.SENT)
                intake.answered(contact)
            return
        if not event.phone:
            self.audit.add(UNIDENTIFIED, actor_id=None, target_id=source.id)
            return
        if not contact:
            contact = ContactService(self.db, self.organization_id).add(
                name=event.name or f"WhatsApp {event.phone[-4:]}", phone=event.phone, email=None
            )
            self.db.flush()
        self._add(contact, event, Direction.IN, None)
        intake.conversation(source, contact, event.at)

    def _find(self, phone: str | None) -> Contact | None:
        contacts = ContactService(self.db, self.organization_id)
        for option in phone_variants(phone) if phone else []:
            if found := contacts.find(phone=option, email=None):
                return found
        return None

    def _add(
        self,
        contact: Contact,
        event: Received,
        direction: Direction,
        status: MessageStatus | None,
    ) -> None:
        self.db.add(
            Message(
                organization_id=self.organization_id,
                contact_id=contact.id,
                external_id=event.external_id,
                direction=direction,
                kind=event.kind,
                body=event.body,
                status=status,
                at=event.at,
            )
        )

    # Conversa

    def conversation(self, actor: User, opportunity_id: uuid.UUID, limit: int) -> Conversation:
        card, _history, _tasks = OpportunityService(self.db, self.organization_id).view(
            opportunity_id
        )
        contact = self.contacts.get(card.opportunity.contact_id)
        if not contact:
            raise NotFoundError("Contato não encontrado")
        self._log_once(actor, "conversation.viewed", contact.id)
        found = self.messages.latest(contact.id, limit + 1)
        return Conversation(
            messages=found[-limit:],
            more=len(found) > limit,
            blocked=self._blocked(contact, card.opportunity),
        )

    def send(
        self, actor: User, opportunity_id: uuid.UUID, *, request_id: uuid.UUID, text: str
    ) -> Message:
        gateway = self._gateway()
        opportunities = OpportunityService(self.db, self.organization_id)
        opportunity = opportunities.locked(actor, opportunity_id)
        # Travado até gravar: uma recusa registrada neste instante não é ignorada.
        contact = self.contacts.get(opportunity.contact_id, lock=True)
        if not contact:
            raise NotFoundError("Contato não encontrado")
        if reason := self._blocked(contact, opportunity):
            raise ForbiddenError(reason)
        now = datetime.now(UTC)
        if self.messages.sent_since(now - timedelta(minutes=1)) >= SENT_PER_MINUTE:
            raise TooManyAttemptsError("Muitas mensagens em pouco tempo. Aguarde um minuto")
        source, phone = self._source(), contact.phone or ""
        message = Message(
            id=uuid.uuid4(),
            organization_id=self.organization_id,
            contact_id=contact.id,
            # Escolhido aqui e gravado antes do envio, para reconhecer a mensagem na volta.
            external_id="3EB0" + security.digest(str(request_id))[:18].upper(),
            direction=Direction.OUT,
            kind="text",
            body=text,
            sender_id=actor.id,
            status=MessageStatus.SENDING,
            at=now.replace(microsecond=0),
        )
        self.db.add(message)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Esta mensagem já foi enviada", "request_id") from error
        answered = opportunities.finish_reply_tasks(actor, opportunity)
        self.audit.add("message.sent", actor_id=actor.id, target_id=contact.id)
        self.db.commit()

        # Fora da transação: o banco não fica travado enquanto o WhatsApp responde.
        failure: AppError | None = None
        status = MessageStatus.SENT
        try:
            gateway.send(str(source.id), phone=phone, text=text, message_id=message.external_id)
        except UncertainError:
            status = MessageStatus.SENDING  # o aviso de entrega dirá se chegou
        except AppError as error:
            status, failure = MessageStatus.FAILED, error
        if saved := self.messages.by_external(message.external_id):
            self._advance(saved, status)
        if failure:
            opportunities.reopen_reply_tasks(actor, answered)
        self.db.commit()
        if failure:
            raise failure
        return message

    def _blocked(self, contact: Contact, opportunity: Opportunity) -> str | None:
        source = self.sources.whatsapp()
        return blocked_reason(
            connected=bool(self.gateway and source and source.active),
            phone=contact.phone,
            consent=contact.consent,
            wrote=self.messages.wrote(contact.id),
            lost=opportunity.status == OpportunityStatus.LOST,
        )

    @staticmethod
    def _advance(message: Message, status: MessageStatus) -> None:
        if message.status:
            message.status = next_status(message.status, status)

    def _connection(self, source: LeadSource | None) -> Connection:
        if not self.gateway:
            return Connection(ConnectionState.OFF)
        try:
            # Também sem número cadastrado: mostra cedo que falta ativar a licença.
            return self.gateway.connection(str(source.id if source else self.organization_id))
        except UnlicensedError:
            return Connection(ConnectionState.UNLICENSED)
        except UnavailableError:
            return Connection(ConnectionState.UNAVAILABLE)

    def _gateway(self) -> Evolution:
        if not self.gateway:
            raise UnavailableError("O WhatsApp não está configurado neste servidor")
        return self.gateway

    def _source(self) -> LeadSource:
        source = self.sources.whatsapp()
        if not source or not source.active:
            raise ConflictError("Prepare a conexão do WhatsApp antes")
        return source

    def _log_once(self, actor: User, action: str, target: uuid.UUID) -> None:
        """A tela se atualiza sozinha: cada consulta é registrada uma vez a cada dez minutos."""
        since = datetime.now(UTC) - AUDIT_WINDOW
        if not self.audit.count(action, target, since, actor_id=actor.id):
            self.audit.add(action, actor_id=actor.id, target_id=target)
            self.db.commit()
