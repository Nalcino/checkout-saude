import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base, EncryptedText
from app.model.user import NOW


class ChargeStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    REFUSED = "refused"
    CANCELLED = "cancelled"


class CardFeePayer(StrEnum):
    PROFESSIONAL = "professional"
    PATIENT = "patient"


class Charge(Base):
    """Cobrança. Valores em centavos e percentuais em pontos-base, sempre inteiros."""

    __tablename__ = "charges"
    __table_args__ = (
        # Reenviar o mesmo formulário não cria duas cobranças.
        UniqueConstraint("professional_id", "request_id", name="uq_charges_request"),
        CheckConstraint(
            "status IN ('new', 'contacted', 'refused', 'cancelled')", name="ck_charges_status"
        ),
        CheckConstraint("amount_cents > 0", name="ck_charges_amount"),
        CheckConstraint("max_discount_bps BETWEEN 0 AND 9000", name="ck_charges_max_discount"),
        CheckConstraint(
            "discount_bps BETWEEN 0"
            " AND GREATEST(max_discount_bps, COALESCE(approved_discount_bps, 0))",
            name="ck_charges_discount",
        ),
        CheckConstraint("max_installments BETWEEN 1 AND 12", name="ck_charges_installments"),
        Index("ix_charges_professional", "professional_id", "created_at", "id"),
        Index("ix_charges_seller", "seller_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID]
    professional_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    seller_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default=ChargeStatus.NEW)

    # Dados pessoais e de saúde (LGPD, art. 11): cifrados na aplicação.
    patient_name: Mapped[str] = mapped_column(EncryptedText)
    patient_phone: Mapped[str] = mapped_column(EncryptedText)
    patient_email: Mapped[str] = mapped_column(EncryptedText)
    procedure: Mapped[str] = mapped_column(EncryptedText)
    included: Mapped[str] = mapped_column(EncryptedText)
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    amount_cents: Mapped[int] = mapped_column(BigInteger)
    max_discount_bps: Mapped[int]
    discount_bps: Mapped[int] = mapped_column(default=0)
    requested_discount_bps: Mapped[int | None]
    approved_discount_bps: Mapped[int | None]
    max_installments: Mapped[int]
    card_fee_payer: Mapped[str] = mapped_column(String(20))

    # Copiados do profissional na criação: mudar o contrato não altera vendas antigas.
    commission_bps: Mapped[int]
    platform_fee_bps: Mapped[int]

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)


class AuditLog(Base):
    """Quem fez o quê e quando. O usuário da API no banco só pode inserir e ler."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_target", "target_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[uuid.UUID | None]
    # Nunca recebe dados do paciente, só números como "500 bps".
    detail: Mapped[str | None] = mapped_column(String(200))
