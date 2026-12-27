import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base, EncryptedText


class Consent(StrEnum):
    """A pessoa autorizou a clínica a entrar em contato?"""

    UNKNOWN = "unknown"
    GRANTED = "granted"
    REFUSED = "refused"


class Contact(Base):
    """Pessoa atendida por uma clínica. Dados pessoais cifrados; a busca usa os índices HMAC."""

    __tablename__ = "contacts"
    __table_args__ = (
        # Alvo das chaves estrangeiras compostas, que impedem ligar dados de duas clínicas.
        UniqueConstraint("organization_id", "id", name="uq_contacts_organization_id"),
        UniqueConstraint("organization_id", "phone_index", name="uq_contacts_phone"),
        CheckConstraint("num_nonnulls(phone, email) >= 1", name="ck_contacts_reachable"),
        CheckConstraint("consent IN ('unknown', 'granted', 'refused')", name="ck_contacts_consent"),
        CheckConstraint(
            "(consent = 'unknown') = (consent_at IS NULL)"
            " AND (consent = 'unknown') = (consent_origin IS NULL)",
            name="ck_contacts_consent_known",
        ),
        Index("ix_contacts_email", "organization_id", "email_index"),
        Index("ix_contacts_created", "organization_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(EncryptedText)
    phone: Mapped[str | None] = mapped_column(EncryptedText)
    email: Mapped[str | None] = mapped_column(EncryptedText)
    phone_index: Mapped[str | None] = mapped_column(String(64))
    email_index: Mapped[str | None] = mapped_column(String(64))
    consent: Mapped[str] = mapped_column(String(10), default=Consent.UNKNOWN)
    # Quando e por onde a resposta chegou, para poder comprová-la.
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_origin: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
