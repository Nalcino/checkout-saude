import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base


class LeadSource(Base):
    """Sistema externo que envia leads para um funil. O código dele só alcança uma clínica."""

    __tablename__ = "lead_sources"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_lead_sources_token"),
        Index("uq_lead_sources_name", "organization_id", text("lower(name)"), unique=True),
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
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Contagem do minuto atual, para conter um código vazado ou um sistema em repetição.
    window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_count: Mapped[int] = mapped_column(default=0)
