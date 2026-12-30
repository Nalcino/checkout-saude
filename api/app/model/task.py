import uuid
from datetime import datetime, timedelta

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.model.base import Base, EncryptedText

# Tempo para responder quem procurou a clínica ou fazer o primeiro contato.
REPLY_SLA = timedelta(minutes=20)


class Task(Base):
    """Próxima ação de uma oportunidade. O responsável é sempre o da oportunidade."""

    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("organization_id", "request_id", name="uq_tasks_request"),
        ForeignKeyConstraint(
            ["organization_id", "opportunity_id"],
            ["opportunities.organization_id", "opportunities.id"],
            name="fk_tasks_opportunity",
        ),
        ForeignKeyConstraint(
            ["organization_id", "appointment_id"],
            ["appointments.organization_id", "appointments.id"],
            name="fk_tasks_appointment",
        ),
        CheckConstraint("done_at IS NOT NULL OR done_by IS NULL", name="ck_tasks_done"),
        Index("ix_tasks_opportunity", "opportunity_id", "due_at", "id"),
        Index(
            "ix_tasks_pending",
            "organization_id",
            "due_at",
            "id",
            postgresql_where=text("done_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID]
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    opportunity_id: Mapped[uuid.UUID]
    # Criada pela agenda: a consulta seguir em frente conclui a tarefa.
    appointment_id: Mapped[uuid.UUID | None]
    # Cifrado: "ligar sobre o implante" também é dado de saúde.
    title: Mapped[str] = mapped_column(EncryptedText)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Vazio nas criadas pelo sistema: são as que têm prazo de resposta.
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Vazio também na concluída por uma resposta pelo celular da clínica.
    done_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    @property
    def sla_minutes(self) -> int | None:
        return None if self.created_by else int(REPLY_SLA.total_seconds() // 60)
