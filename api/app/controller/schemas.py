"""Contratos de entrada e saída da API (a "view" do MVC). Campos desconhecidos são recusados."""

import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.model import Role


def _clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("não pode ficar vazio")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in value):
        raise ValueError("contém caracteres inválidos")
    return value


Name = Annotated[str, Field(max_length=120), AfterValidator(_clean)]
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
