import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base, EncryptedText


class GoogleStatus(StrEnum):
    WAITING = "waiting"  # link gerado, ninguém concluiu ainda
    CONNECTED = "connected"
    BROKEN = "broken"  # o Google deixou de aceitar: autorização retirada ou vencida
    OFF = "off"


class GoogleLink(Base):
    """Autorização que um profissional deu para o CRM usar a agenda dele no Google."""

    __tablename__ = "google_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "professional_id"],
            ["professionals.organization_id", "professionals.id"],
            name="fk_google_links_professional",
        ),
        CheckConstraint(
            "status IN ('waiting', 'connected', 'broken', 'off')", name="ck_google_links_status"
        ),
        CheckConstraint(
            "status <> 'connected' OR (refresh_token IS NOT NULL"
            " AND calendar_id IS NOT NULL AND target_id IS NOT NULL)",
            name="ck_google_links_connected",
        ),
    )

    professional_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    status: Mapped[str] = mapped_column(String(10))
    # Link enviado ao profissional. Deixa de valer quando ele conclui.
    link_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    link_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Uma ida ao Google, presa ao navegador que a começou.
    state_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    state_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verifier: Mapped[str | None] = mapped_column(EncryptedText)
    refresh_token: Mapped[str | None] = mapped_column(EncryptedText)
    # O código da agenda principal é o e-mail da pessoa.
    calendar_id: Mapped[str | None] = mapped_column(EncryptedText)
    calendar_name: Mapped[str | None] = mapped_column(EncryptedText)
    # A agenda "ANX", criada por nós na conta dela.
    target_id: Mapped[str | None] = mapped_column(EncryptedText)


class GoogleEvent(Base):
    """O que a agenda "ANX" já mostra. A diferença para as consultas é o que falta enviar."""

    __tablename__ = "google_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "appointment_id"],
            ["appointments.organization_id", "appointments.id"],
            name="fk_google_events_appointment",
        ),
        ForeignKeyConstraint(
            ["organization_id", "professional_id"],
            ["professionals.organization_id", "professionals.id"],
            name="fk_google_events_professional",
        ),
    )

    appointment_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    professional_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
