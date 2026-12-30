import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base, EncryptedText


class OpportunityStatus(StrEnum):
    OPEN = "open"
    WON = "won"
    LOST = "lost"


class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_opportunities_organization_id"),
        # Reenviar o mesmo formulário não cria duas oportunidades.
        UniqueConstraint("organization_id", "request_id", name="uq_opportunities_request"),
        ForeignKeyConstraint(
            ["organization_id", "contact_id"],
            ["contacts.organization_id", "contacts.id"],
            name="fk_opportunities_contact",
        ),
        ForeignKeyConstraint(
            ["organization_id", "pipeline_id", "stage_id"],
            ["stages.organization_id", "stages.pipeline_id", "stages.id"],
            name="fk_opportunities_stage",
        ),
        ForeignKeyConstraint(
            ["organization_id", "loss_reason_id"],
            ["loss_reasons.organization_id", "loss_reasons.id"],
            name="fk_opportunities_loss_reason",
        ),
        CheckConstraint("status IN ('open', 'won', 'lost')", name="ck_opportunities_status"),
        CheckConstraint(
            "(status = 'lost') = (loss_reason_id IS NOT NULL)", name="ck_opportunities_loss"
        ),
        CheckConstraint("(status = 'open') = (closed_at IS NULL)", name="ck_opportunities_closed"),
        CheckConstraint("value_cents >= 0", name="ck_opportunities_value"),
        Index("ix_opportunities_board", "stage_id", "status", "stage_changed_at", "id"),
        Index("ix_opportunities_contact", "organization_id", "contact_id"),
        Index("ix_opportunities_created", "organization_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID]
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    contact_id: Mapped[uuid.UUID]
    pipeline_id: Mapped[uuid.UUID]
    stage_id: Mapped[uuid.UUID]
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Cifrado: costuma dizer o procedimento de interesse, que é dado de saúde.
    title: Mapped[str] = mapped_column(EncryptedText)
    # Por onde chegou: planilha ou integração. Vazia quando foi cadastrada na tela.
    source: Mapped[str | None] = mapped_column(String(80))
    value_cents: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10), default=OpportunityStatus.OPEN)
    loss_reason_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stage_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OpportunityEvent(Base):
    """Histórico que só cresce. É a base dos indicadores de conversão e tempo por etapa."""

    __tablename__ = "opportunity_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "opportunity_id"],
            ["opportunities.organization_id", "opportunities.id"],
            name="fk_opportunity_events_opportunity",
        ),
        # O mesmo lead reenviado por uma integração é registrado uma vez só.
        UniqueConstraint("organization_id", "request_id", name="uq_opportunity_events_request"),
        Index("ix_opportunity_events_opportunity", "opportunity_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    organization_id: Mapped[uuid.UUID]
    opportunity_id: Mapped[uuid.UUID]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    request_id: Mapped[uuid.UUID | None]
    # Vazio quando quem agiu foi uma integração.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20))
    from_stage_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stages.id"))
    to_stage_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stages.id"))
    # Texto da anotação ou da tarefa. Cifrado: costuma falar do tratamento.
    note: Mapped[str | None] = mapped_column(EncryptedText)
    # Horário da consulta, nos registros da agenda. A tela mostra no fuso de quem vê.
    appointment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
