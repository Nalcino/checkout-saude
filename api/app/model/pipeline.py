import uuid

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base


class Pipeline(Base):
    __tablename__ = "pipelines"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_pipelines_organization_id"),
        Index("uq_pipelines_name", "organization_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(80))
    position: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)


class Stage(Base):
    """Etapa do funil. Removida pela tela, fica inativa para preservar o histórico."""

    __tablename__ = "stages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "pipeline_id"],
            ["pipelines.organization_id", "pipelines.id"],
            name="fk_stages_pipeline",
        ),
        UniqueConstraint("organization_id", "pipeline_id", "id", name="uq_stages_pipeline"),
        CheckConstraint(
            "appointment IN ('scheduled', 'confirmed', 'attended')", name="ck_stages_appointment"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    pipeline_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(60))
    position: Mapped[int]
    # Chegar a uma etapa de ganho fecha a oportunidade como ganha.
    won: Mapped[bool] = mapped_column(default=False)
    # Situação da consulta que traz o card para cá. O nome da etapa é livre.
    appointment: Mapped[str | None] = mapped_column(String(10))
    active: Mapped[bool] = mapped_column(default=True)


class LossReason(Base):
    __tablename__ = "loss_reasons"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_loss_reasons_organization_id"),
        Index("uq_loss_reasons_name", "organization_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(default=True)
