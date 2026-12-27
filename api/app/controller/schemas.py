"""Contratos de entrada e saída da API (a "view" do MVC). Campos desconhecidos são recusados."""

import re
import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    model_validator,
)

from app.model import OpportunityStatus, Role
from app.repository.opportunity_repository import Card


def _clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("não pode ficar vazio")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in value):
        raise ValueError("contém caracteres inválidos")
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
    organizations: list[OrganizationRef] = Field(
        description="Vazia para gestor e superadministrador, que alcançam todas"
    )


class InviteOut(BaseModel):
    invite_token: str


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
    created_at: datetime


# Funis


class StageIn(Input):
    id: uuid.UUID | None = Field(default=None, description="Vazio para uma etapa nova")
    name: Annotated[str, Field(max_length=60), AfterValidator(_clean)]
    won: bool = False


class PipelineIn(Input):
    name: Annotated[str, Field(max_length=80), AfterValidator(_clean)]
    stages: list[StageIn] = Field(min_length=1, max_length=30)


class PipelineEditIn(PipelineIn):
    active: bool


class StageOut(Output):
    id: uuid.UUID
    name: str
    won: bool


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
    created_at: datetime
    stage_changed_at: datetime
    closed_at: datetime | None

    @classmethod
    def of(cls, card: Card) -> "OpportunityOut":
        own = {f: getattr(card.opportunity, f) for f in cls.model_fields if not f.endswith("_name")}
        return cls(**own, contact_name=card.contact_name, owner_name=card.owner_name)


class EventOut(Output):
    at: datetime
    kind: str
    actor_name: str
    from_stage: str | None
    to_stage: str | None


class OpportunityDetailOut(BaseModel):
    opportunity: OpportunityOut
    history: list[EventOut]


class ColumnOut(BaseModel):
    stage: StageOut
    count: int
    value_cents: int
    cards: list[OpportunityOut] = Field(description="Os 50 mais recentes; count traz o total")


class OperatorOut(Output):
    id: uuid.UUID
    name: str
