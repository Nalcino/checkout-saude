"""Contratos de entrada e saída da API (a "view" do MVC). Campos desconhecidos são recusados."""

import re
import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.model import CardFeePayer, Charge, ChargeStatus, Role, User
from app.service.charge_rules import discount_limit, split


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


def _consent(value: bool) -> bool:
    if not value:
        raise ValueError("o paciente precisa autorizar o compartilhamento dos dados")
    return value


Text = Annotated[str, AfterValidator(_clean)]
Phone = Annotated[str, Field(max_length=30), AfterValidator(_phone)]
NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=128)]
Discount = Annotated[int, Field(ge=0, le=9000, description="Pontos-base: 500 = 5%")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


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


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    specialty: str
    seller_id: uuid.UUID
    commission_bps: int
    platform_fee_bps: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    email: str
    role: Role
    active: bool
    professional: ProfileOut | None = Field(default=None, validation_alias="profile")


# Administração


class ProfileIn(Input):
    specialty: Text = Field(max_length=80)
    seller_id: uuid.UUID
    commission_bps: int = Field(ge=0, le=5000)
    platform_fee_bps: int = Field(ge=0, le=5000)


class UserIn(Input):
    name: Text = Field(max_length=120)
    email: EmailStr
    role: Role
    professional: ProfileIn | None = None


class ActiveIn(Input):
    active: bool


class InviteOut(BaseModel):
    invite_token: str


class UserCreatedOut(InviteOut):
    user: UserOut


# Cobranças


class ChargeData(Input):
    patient_name: Text = Field(max_length=120)
    patient_phone: Phone
    patient_email: EmailStr
    procedure: Text = Field(max_length=200)
    included: list[Annotated[Text, Field(max_length=200)]] = Field(min_length=1, max_length=30)
    amount_cents: int = Field(ge=100, le=100_000_000_00)
    max_discount_bps: Discount
    max_installments: int = Field(ge=1, le=12)
    card_fee_payer: CardFeePayer

    def to_model(self) -> dict:
        data = self.model_dump(include=set(ChargeData.model_fields))
        return data | {"included": "\n".join(self.included)}


class ChargeIn(ChargeData):
    request_id: uuid.UUID = Field(description="Gerado pela tela; repetir o envio não duplica")
    # Só aceita true: sem autorização do paciente, os dados não são gravados.
    patient_consent: Annotated[bool, AfterValidator(_consent)]


class DiscountIn(Input):
    discount_bps: Discount


class DecisionIn(DiscountIn):
    approve: bool


class ChargeSummaryOut(BaseModel):
    id: uuid.UUID
    status: ChargeStatus
    patient_name: str
    procedure: str
    price_cents: int
    requested_discount_bps: int | None
    created_at: datetime

    @classmethod
    def fields_of(cls, c: Charge) -> dict:
        return {
            "id": c.id,
            "status": c.status,
            "patient_name": c.patient_name,
            "procedure": c.procedure,
            "price_cents": split(
                c.amount_cents, c.discount_bps, c.commission_bps, c.platform_fee_bps
            ).price,
            "requested_discount_bps": c.requested_discount_bps,
            "created_at": c.created_at,
        }

    @classmethod
    def of(cls, charge: Charge) -> "ChargeSummaryOut":
        return cls(**cls.fields_of(charge))


class ChargeOut(ChargeSummaryOut):
    patient_phone: str | None
    patient_email: str | None
    included: list[str]
    amount_cents: int
    discount_bps: int
    max_discount_bps: int
    discount_limit_bps: int
    max_installments: int
    card_fee_payer: CardFeePayer
    commission_bps: int
    commission_cents: int
    # Só o profissional vê estes dois; para o seller vêm nulos.
    platform_fee_cents: int | None
    professional_net_cents: int | None

    @classmethod
    def for_user(cls, c: Charge, user: User) -> "ChargeOut":
        parts = split(c.amount_cents, c.discount_bps, c.commission_bps, c.platform_fee_bps)
        owner = user.role == Role.PROFESSIONAL
        # Cobrança cancelada: o seller não tem mais motivo para ver o contato.
        contact = owner or c.status != ChargeStatus.CANCELLED
        return cls(
            **cls.fields_of(c),
            patient_phone=c.patient_phone if contact else None,
            patient_email=c.patient_email if contact else None,
            included=c.included.split("\n"),
            amount_cents=c.amount_cents,
            discount_bps=c.discount_bps,
            max_discount_bps=c.max_discount_bps,
            discount_limit_bps=discount_limit(c.max_discount_bps, c.approved_discount_bps),
            max_installments=c.max_installments,
            card_fee_payer=c.card_fee_payer,
            commission_bps=c.commission_bps,
            commission_cents=parts.commission,
            platform_fee_cents=parts.platform_fee if owner else None,
            professional_net_cents=parts.professional_net if owner else None,
        )


class HistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    at: datetime
    action: str
    detail: str | None


class ChargeDetailOut(BaseModel):
    charge: ChargeOut
    history: list[HistoryOut]
