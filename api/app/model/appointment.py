import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base


class AppointmentStatus(StrEnum):
    SCHEDULED = "scheduled"
    CONFIRMED = "confirmed"
    ATTENDED = "attended"
    MISSED = "missed"
    CANCELED = "canceled"


# Ainda vai acontecer, ou falta registrar o que houve.
UPCOMING = (AppointmentStatus.SCHEDULED, AppointmentStatus.CONFIRMED)

NO_OVERLAP = "ex_appointments_professional"
ONE_UPCOMING = "uq_appointments_upcoming"


class Professional(Base):
    """Quem atende na clínica. Não é uma conta: não entra no sistema."""

    __tablename__ = "professionals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_professionals_organization_id"),
        Index("uq_professionals_name", "organization_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(default=True)


class Appointment(Base):
    """Consulta de uma oportunidade. Remarcar muda esta; voltar depois de uma falta cria outra."""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_appointments_organization_id"),
        UniqueConstraint("organization_id", "request_id", name="uq_appointments_request"),
        ForeignKeyConstraint(
            ["organization_id", "opportunity_id"],
            ["opportunities.organization_id", "opportunities.id"],
            name="fk_appointments_opportunity",
        ),
        ForeignKeyConstraint(
            ["organization_id", "professional_id"],
            ["professionals.organization_id", "professionals.id"],
            name="fk_appointments_professional",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'confirmed', 'attended', 'missed', 'canceled')",
            name="ck_appointments_status",
        ),
        CheckConstraint("ends_at > starts_at", name="ck_appointments_period"),
        # Duas pessoas no mesmo horário do profissional: quem recusa é o próprio banco.
        ExcludeConstraint(
            ("professional_id", "="),
            (func.tstzrange(text("starts_at"), text("ends_at")), "&&"),
            name=NO_OVERLAP,
            using="gist",
            where=text("status IN ('scheduled', 'confirmed', 'attended')"),
        ),
        Index(
            ONE_UPCOMING,
            "opportunity_id",
            unique=True,
            postgresql_where=text("status IN ('scheduled', 'confirmed')"),
        ),
        Index("ix_appointments_opportunity", "opportunity_id", "starts_at"),
        Index("ix_appointments_agenda", "organization_id", "starts_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID]
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    opportunity_id: Mapped[uuid.UUID]
    professional_id: Mapped[uuid.UUID]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default=AppointmentStatus.SCHEDULED)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))

    @property
    def minutes(self) -> int:
        return int((self.ends_at - self.starts_at).total_seconds() // 60)
