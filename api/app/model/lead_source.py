import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base


class LeadSource(Base):
    """Sistema externo que envia leads para um funil. O código dele só alcança uma clínica."""

    __tablename__ = "lead_sources"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_lead_sources_organization_id"),
        UniqueConstraint("token_hash", name="uq_lead_sources_token"),
        Index("uq_lead_sources_name", "organization_id", text("lower(name)"), unique=True),
        Index(
            "uq_lead_sources_whatsapp",
            "organization_id",
            unique=True,
            postgresql_where=text("whatsapp"),
        ),
        Index(
            "uq_lead_sources_page",
            "organization_id",
            unique=True,
            postgresql_where=text("page_id IS NOT NULL"),
        ),
        CheckConstraint("NOT whatsapp OR page_id IS NULL", name="ck_lead_sources_kind"),
        ForeignKeyConstraint(
            ["organization_id", "pipeline_id"],
            ["pipelines.organization_id", "pipelines.id"],
            name="fk_lead_sources_pipeline",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    pipeline_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(default=True)
    # O número de WhatsApp da clínica. No máximo um, com a conexão guardada na Evolution API.
    whatsapp: Mapped[bool] = mapped_column(default=False, server_default=false())
    # A página da clínica no Facebook. No máximo uma. Vazia nas demais integrações.
    page_id: Mapped[str | None] = mapped_column(String(30))
    page_name: Mapped[str | None] = mapped_column(String(200))
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Contagem do minuto atual, para conter um código vazado ou um sistema em repetição.
    window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_count: Mapped[int] = mapped_column(default=0)


class LeadSourceOwner(Base):
    """Operador na fila de uma integração. O próximo lead vai para quem espera há mais tempo."""

    __tablename__ = "lead_source_owners"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "source_id"],
            ["lead_sources.organization_id", "lead_sources.id"],
            name="fk_lead_source_owners_source",
        ),
        # Quem perde o acesso à clínica sai da fila junto.
        ForeignKeyConstraint(
            ["user_id", "organization_id"],
            ["memberships.user_id", "memberships.organization_id"],
            name="fk_lead_source_owners_membership",
            ondelete="CASCADE",
        ),
        Index("ix_lead_source_owners_membership", "user_id", "organization_id"),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[uuid.UUID]
    last_assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
