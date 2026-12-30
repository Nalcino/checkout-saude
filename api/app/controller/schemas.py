"""Contratos de entrada e saída da API (a "view" do MVC). Campos desconhecidos são recusados."""

import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    model_validator,
)

from app.gateway.evolution import ConnectionState
from app.model import (
    AppointmentStatus,
    Consent,
    Direction,
    GoogleLink,
    GoogleStatus,
    MessageKind,
    MessageStatus,
    OpportunityStatus,
    Professional,
    Role,
)
from app.repository.appointment_repository import AgendaRow
from app.repository.opportunity_repository import Card
from app.repository.task_repository import PendingTask
from app.service.google_service import Busy, current_status
from app.service.intake_service import Lead, Outcome
from app.service.meta_service import MetaState


def _clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("não pode ficar vazio")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in value):
        raise ValueError("contém caracteres inválidos")
    return value


def _note(value: str) -> str:
    """Como _clean, mas aceita quebras de linha."""
    value = value.replace("\r\n", "\n").strip()
    _clean(value.replace("\n", " "))
    return value


def _phone(value: str) -> str:
    digits = re.sub(r"[\s()+.\-]", "", value)
    if re.fullmatch(r"55[0-9]{10,11}", digits):
        digits = digits[2:]
    if not re.fullmatch(r"[1-9][0-9]{9,10}", digits):
        raise ValueError("deve ter DDD e número")
    return digits


Name = Annotated[str, Field(max_length=120), AfterValidator(_clean)]
Phone = Annotated[str, Field(max_length=30), AfterValidator(_phone)]
# Faixa plausível: um ano digitado errado não some da lista nem estoura a conversão de fuso.
DueAt = Annotated[
    AwareDatetime,
    Field(ge=datetime(2020, 1, 1, tzinfo=UTC), le=datetime(2100, 1, 1, tzinfo=UTC)),
]
Cents = Annotated[int, Field(ge=0, le=10_000_000_000)]
NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=128)]
OrganizationIds = Annotated[set[uuid.UUID], Field(max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ActiveIn(Input):
    active: bool


# Clínicas


class OrganizationIn(Input):
    name: Name


class OrganizationOut(Output):
    id: uuid.UUID
    name: str
    active: bool
    created_at: datetime


class OrganizationRef(Output):
    id: uuid.UUID
    name: str


# Autenticação


class LoginIn(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class PasswordIn(Input):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: NewPassword


class AcceptInviteIn(Input):
    token: SecretStr = Field(min_length=1, max_length=100)
    password: NewPassword


# Usuários


class UserIn(Input):
    name: Name
    email: EmailStr
    role: Role
    organization_ids: OrganizationIds = Field(
        default_factory=set, description="Cliente: exatamente uma. Operador: nenhuma ou várias"
    )


class OrganizationIdsIn(Input):
    organization_ids: OrganizationIds


class UserOut(Output):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    active: bool
    pending: bool = Field(description="Ainda não aceitou o primeiro convite")
    organizations: list[OrganizationRef] = Field(
        description="Vazia para gestor e superadministrador, que alcançam todas"
    )


class InviteOut(BaseModel):
    invite_token: str
    valid_hours: int


class UserCreatedOut(InviteOut):
    user: UserOut


# Contatos


class ContactIn(Input):
    name: Name
    phone: Phone | None = None
    email: EmailStr | None = None

    @model_validator(mode="after")
    def _reachable(self) -> "ContactIn":
        if not self.phone and not self.email:
            raise ValueError("informe telefone ou e-mail")
        return self


class ConsentIn(Input):
    consent: Consent


class ContactSearchIn(Input):
    """Vai no corpo, não na URL, para dados pessoais não pararem em logs de acesso."""

    name: Annotated[str, Field(min_length=2, max_length=120), AfterValidator(_clean)] | None = None
    phone: Phone | None = None
    email: EmailStr | None = None

    @model_validator(mode="after")
    def _only_one(self) -> "ContactSearchIn":
        if sum(v is not None for v in (self.name, self.phone, self.email)) != 1:
            raise ValueError("informe só um: nome, telefone ou e-mail")
        return self


class ContactOut(Output):
    id: uuid.UUID
    name: str
    phone: str | None
    email: str | None
    consent: Consent
    consent_at: datetime | None
    consent_origin: str | None
    created_at: datetime


# Funis


# Situação da consulta que traz o card para a etapa.
StageAppointment = Literal["scheduled", "confirmed", "attended"]


class StageIn(Input):
    id: uuid.UUID | None = Field(default=None, description="Vazio para uma etapa nova")
    name: Annotated[str, Field(max_length=60), AfterValidator(_clean)]
    won: bool = False
    appointment: StageAppointment | None = Field(
        default=None, description="Situação da consulta que traz o card para esta etapa"
    )


class PipelineIn(Input):
    name: Annotated[str, Field(max_length=80), AfterValidator(_clean)]
    stages: list[StageIn] = Field(min_length=1, max_length=30)


class PipelineEditIn(PipelineIn):
    active: bool
    seen: PipelineIn | None = Field(
        default=None, description="O funil como a tela o abriu. Se alguém já o mudou, responde 409"
    )


class StageOut(Output):
    id: uuid.UUID
    name: str
    won: bool
    appointment: StageAppointment | None


class PipelineOut(BaseModel):
    id: uuid.UUID
    name: str
    active: bool
    stages: list[StageOut]


class LossReasonIn(Input):
    name: Annotated[str, Field(max_length=80), AfterValidator(_clean)]


class LossReasonEditIn(LossReasonIn):
    active: bool


class LossReasonOut(Output):
    id: uuid.UUID
    name: str
    active: bool


# Tarefas


class TaskEditIn(Input):
    title: Name
    due_at: DueAt


class TaskIn(TaskEditIn):
    request_id: uuid.UUID = Field(description="Gerado pela tela; repetir o envio não duplica")


class TaskDoneIn(Input):
    done: bool


class TaskOut(Output):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    title: str
    due_at: datetime
    done_at: datetime | None
    sla_minutes: int | None = Field(
        description="Prazo de resposta, contado até due_at. Vazio nas tarefas criadas por alguém"
    )


class PendingTaskOut(TaskOut):
    contact_id: uuid.UUID
    contact_name: str
    owner_name: str | None
    pipeline_id: uuid.UUID

    @classmethod
    def of(cls, item: PendingTask) -> "PendingTaskOut":
        return cls(
            **TaskOut.model_validate(item.task).model_dump(),
            contact_id=item.contact_id,
            contact_name=item.contact_name,
            owner_name=item.owner_name,
            pipeline_id=item.pipeline_id,
        )


# Agenda


class ProfessionalIn(Input):
    name: Name


class ProfessionalEditIn(ProfessionalIn):
    active: bool


class ProfessionalOut(BaseModel):
    id: uuid.UUID
    name: str
    active: bool
    google: GoogleStatus | None = Field(description="Vazio quando este servidor não tem o Google")
    google_calendar: str | None = Field(description="Pode ser um e-mail: só a gestão recebe")

    @classmethod
    def of(
        cls, professional: Professional, link: GoogleLink | None, *, enabled: bool, staff: bool
    ) -> "ProfessionalOut":
        return cls(
            id=professional.id,
            name=professional.name,
            active=professional.active,
            google=current_status(link) if enabled else None,
            google_calendar=link.calendar_name if link and staff else None,
        )


class GoogleLinkOut(BaseModel):
    token: str
    valid_hours: int


class GoogleTokenIn(Input):
    token: SecretStr = Field(min_length=1, max_length=100)


class GoogleInvitationOut(Output):
    organization_name: str
    professional_name: str


class GoogleStartOut(BaseModel):
    url: str


class GoogleFinishIn(Input):
    state: SecretStr = Field(min_length=1, max_length=100)
    code: SecretStr = Field(min_length=1, max_length=2000)


class GoogleCalendarIn(Input):
    calendar_id: str = Field(min_length=1, max_length=500)


class GoogleCalendarOut(Output):
    id: str
    name: str
    primary: bool


class BusyPeriodOut(BaseModel):
    professional_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime


class BusyOut(BaseModel):
    periods: list[BusyPeriodOut]
    unknown: list[uuid.UUID] = Field(description="Profissionais que não deu para consultar agora")

    @classmethod
    def of(cls, busy: Busy) -> "BusyOut":
        periods = [
            BusyPeriodOut(professional_id=who, starts_at=p.start, ends_at=p.end)
            for who, p in busy.periods
        ]
        return cls(periods=periods, unknown=busy.unknown)


class SlotIn(Input):
    professional_id: uuid.UUID
    starts_at: DueAt
    minutes: int = Field(ge=5, le=720)


class AppointmentIn(SlotIn):
    request_id: uuid.UUID = Field(description="Gerado pela tela; repetir o envio não duplica")


SeenAt = Annotated[
    AwareDatetime,
    Field(description="O horário que a tela mostrava. Se alguém remarcou, responde 409"),
]


class AppointmentEditIn(SlotIn):
    seen_at: SeenAt


class AppointmentStatusIn(Input):
    status: Literal[
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.ATTENDED,
        AppointmentStatus.MISSED,
        AppointmentStatus.CANCELED,
    ]
    seen_at: SeenAt


class AppointmentOut(Output):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    professional_id: uuid.UUID
    starts_at: datetime
    minutes: int
    status: AppointmentStatus


class AgendaOut(AppointmentOut):
    professional_name: str
    contact_name: str
    title: str
    pipeline_id: uuid.UUID
    owner_id: uuid.UUID | None
    owner_name: str | None

    @classmethod
    def of(cls, row: AgendaRow) -> "AgendaOut":
        own = AppointmentOut.model_validate(row.appointment).model_dump()
        return cls(**own, **{f: getattr(row, f) for f in cls.model_fields if f not in own})


# Oportunidades


class OpportunityEditIn(Input):
    title: Name
    value_cents: Cents | None = None


class OpportunityIn(OpportunityEditIn):
    request_id: uuid.UUID = Field(description="Gerado pela tela; repetir o envio não duplica")
    contact_id: uuid.UUID
    pipeline_id: uuid.UUID


class MoveIn(Input):
    from_stage_id: uuid.UUID
    to_stage_id: uuid.UUID


class NoteIn(Input):
    text: Annotated[str, Field(max_length=2000), AfterValidator(_note)]


class LoseIn(Input):
    loss_reason_id: uuid.UUID


class OwnerIn(Input):
    owner_id: uuid.UUID | None


class OpportunityOut(Output):
    id: uuid.UUID
    title: str
    value_cents: int | None
    status: OpportunityStatus
    contact_id: uuid.UUID
    contact_name: str
    owner_id: uuid.UUID | None
    owner_name: str | None
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID
    loss_reason_id: uuid.UUID | None
    source: str | None
    created_at: datetime
    stage_changed_at: datetime
    closed_at: datetime | None
    next_task: TaskOut | None = Field(description="Quem espera resposta, ou a que vence primeiro")
    appointment_at: datetime | None = Field(description="Consulta marcada, ainda sem resultado")

    @classmethod
    def of(cls, card: Card) -> "OpportunityOut":
        extra = {
            "contact_name": card.contact_name,
            "owner_name": card.owner_name,
            "appointment_at": card.appointment_at,
            "next_task": TaskOut.model_validate(card.next_task) if card.next_task else None,
        }
        own = {f: getattr(card.opportunity, f) for f in cls.model_fields if f not in extra}
        return cls(**own, **extra)


class EventOut(Output):
    at: datetime
    kind: str
    actor_name: str | None = Field(description="Vazio quando foi uma integração")
    from_stage: str | None
    to_stage: str | None
    note: str | None
    appointment_at: datetime | None = Field(description="Horário da consulta, na agenda")


class OpportunityDetailOut(BaseModel):
    opportunity: OpportunityOut
    history: list[EventOut]
    tasks: list[TaskOut] = Field(description="Só as pendentes")
    appointments: list[AgendaOut] = Field(description="Da mais recente à mais antiga")
    has_messages: bool = Field(description="Há conversa de WhatsApp com este contato")


class ColumnOut(BaseModel):
    stage: StageOut
    count: int
    value_cents: int
    cards: list[OpportunityOut] = Field(description="Os 50 mais recentes; count traz o total")


class OperatorOut(Output):
    id: uuid.UUID
    name: str


# Entrada de leads

SourceName = Annotated[str, Field(max_length=80), AfterValidator(_clean)]


def _unique(ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(set(ids)) != len(ids):
        raise ValueError("não pode repetir")
    return ids


OwnerIds = Annotated[list[uuid.UUID], Field(max_length=50), AfterValidator(_unique)]


class ImportRow(ContactIn):
    title: Name | None = None
    value_cents: Cents | None = None
    consent: Consent = Consent.UNKNOWN


class ImportIn(Input):
    pipeline_id: uuid.UUID
    source: SourceName = Field(description="De onde vieram os contatos")
    owner_ids: OwnerIds = Field(
        default=[], description="Dividem as oportunidades novas em rodízio, nesta ordem"
    )
    rows: list[dict[str, Any]] = Field(
        min_length=1, max_length=100, description="Conferidas uma a uma, no formato de ImportRow"
    )


class RowResultOut(Output):
    outcome: Outcome
    message: str | None


class LeadSourceIn(Input):
    name: SourceName
    pipeline_id: uuid.UUID
    owner_ids: OwnerIds = []


class LeadOwnersIn(Input):
    owner_ids: OwnerIds


class LeadSourceOut(Output):
    id: uuid.UUID
    name: str
    pipeline_id: uuid.UUID
    active: bool
    last_received_at: datetime | None
    owner_ids: list[uuid.UUID] = Field(description="Quem recebe os leads. O primeiro é o próximo")


class LeadTokenOut(BaseModel):
    token: str = Field(description="Exibido uma única vez")


class LeadSourceCreatedOut(LeadTokenOut):
    source: LeadSourceOut


class LeadIn(ContactIn):
    # Formulários mandam campos extras, como utm_source. Recusá-los perderia o lead.
    model_config = ConfigDict(extra="ignore")

    title: Name | None = Field(default=None, description="Procedimento ou interesse")
    message: Annotated[str, Field(max_length=2000), AfterValidator(_note)] | None = None
    consent: bool | None = Field(default=None, description="A pessoa autorizou o contato?")
    external_id: Annotated[str, Field(min_length=1, max_length=200)] | None = Field(
        default=None, description="Id no sistema de origem. Reenviar o mesmo não duplica"
    )

    def lead(self) -> Lead:
        answers = {None: Consent.UNKNOWN, True: Consent.GRANTED, False: Consent.REFUSED}
        return Lead(
            name=self.name,
            phone=self.phone,
            email=self.email,
            title=self.title,
            message=self.message,
            consent=answers[self.consent],
        )


# Meta Lead Ads


class MetaIn(Input):
    page_id: str = Field(pattern=r"^[0-9]{1,30}$")
    pipeline_id: uuid.UUID
    owner_ids: OwnerIds = []


class MetaPageOut(Output):
    id: str
    name: str


class MetaOut(BaseModel):
    state: MetaState
    page_id: str | None
    page_name: str | None
    source: LeadSourceOut | None = Field(description="Vazio se a clínica nunca ligou uma página")
    unreadable: int = Field(
        description="Leads dos últimos 7 dias sem telefone do Brasil nem e-mail válido"
    )


class RecoveryOut(Output):
    added: int
    more: bool = Field(description="Ainda há leads para buscar: chame de novo")


# WhatsApp


class WhatsAppIn(Input):
    pipeline_id: uuid.UUID = Field(description="Funil que recebe quem escreve pela primeira vez")
    owner_ids: OwnerIds = []


class WhatsAppOut(BaseModel):
    state: ConnectionState
    phone: str | None = Field(description="Número conectado, com código do país")
    source: LeadSourceOut | None = Field(description="Vazio se a clínica nunca conectou")
    unidentified: int = Field(
        description="Mensagens dos últimos 7 dias sem telefone visível ou de números do exterior"
    )


class WhatsAppStateOut(BaseModel):
    up: bool | None = Field(description="Número no ar. Vazio se a clínica não tem um conectado")


class QrCodeOut(BaseModel):
    state: ConnectionState
    image: str | None = Field(description="PNG em data URI. Vazio enquanto é gerado")


class MessageIn(Input):
    request_id: uuid.UUID = Field(description="Gerado pela tela; repetir o envio não duplica")
    text: Annotated[str, Field(max_length=4000), AfterValidator(_note)]


class MessageOut(Output):
    id: uuid.UUID
    direction: Direction
    kind: MessageKind
    body: str | None
    status: MessageStatus | None = Field(description="Só no que a clínica enviou")
    at: datetime
    sender_name: str | None = Field(default=None, description="Vazio se foi enviada pelo celular")


class ConversationOut(BaseModel):
    messages: list[MessageOut] = Field(description="Da mais antiga para a mais nova")
    more: bool = Field(description="Há mensagens mais antigas que estas")
    blocked: str | None = Field(description="Por que não se pode escrever. Vazio se pode")


# Indicadores


class SalesOut(Output):
    count: int
    value_cents: int
    with_value: int = Field(description="Vendas com valor preenchido, base do ticket médio")


class VisitsOut(Output):
    attended: int
    missed: int
    unrecorded: int = Field(description="Já passaram e ninguém disse se a pessoa foi")


class StageReachOut(Output):
    name: str
    won: bool
    leads: int = Field(description="Leads do período que chegaram a esta etapa ou passaram dela")


class SourceRowOut(Output):
    name: str | None = Field(description="Vazio para o que foi cadastrado na tela")
    leads: int
    won: int
    value_cents: int


class LossRowOut(Output):
    reason: str
    count: int


class OperatorRowOut(Output):
    name: str | None = Field(description="Vazio para o que está sem responsável")
    open: int
    won: int
    value_cents: int


class DashboardOut(Output):
    leads: int
    previous_leads: int
    attended: int
    first_attendance_seconds: int | None = Field(description="Mediana entre os já atendidos")
    sales: SalesOut
    previous_sales: SalesOut
    visits: VisitsOut = Field(description="Consultas com horário no período")
    funnel: list[StageReachOut]
    sources: list[SourceRowOut]
    losses: list[LossRowOut]
    operators: list[OperatorRowOut] | None = Field(description="Só para a gestão")
