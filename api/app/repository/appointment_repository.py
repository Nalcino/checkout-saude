import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.model import (
    UPCOMING,
    Appointment,
    AppointmentStatus,
    Contact,
    Opportunity,
    Professional,
    User,
)


@dataclass(frozen=True)
class AgendaRow:
    """Consulta com o que a agenda mostra da oportunidade."""

    appointment: Appointment
    professional_name: str
    contact_name: str
    title: str
    pipeline_id: uuid.UUID
    owner_id: uuid.UUID | None
    owner_name: str | None


class AppointmentRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id

    def get(self, appointment_id: uuid.UUID, *, fresh: bool = False) -> Appointment | None:
        return self.db.scalar(
            select(Appointment)
            .where(
                Appointment.organization_id == self.organization_id,
                Appointment.id == appointment_id,
            )
            .execution_options(populate_existing=fresh)
        )

    def upcoming_of(self, opportunity_id: uuid.UUID) -> Appointment | None:
        """O banco garante que há no máximo uma."""
        return self.db.scalar(
            select(Appointment)
            .where(
                Appointment.organization_id == self.organization_id,
                Appointment.opportunity_id == opportunity_id,
                Appointment.status.in_(UPCOMING),
            )
            .execution_options(populate_existing=True)
        )

    def of_opportunity(self, opportunity_id: uuid.UUID) -> "list[AgendaRow]":
        """Da mais recente à mais antiga, sem as canceladas."""
        query = self._rows().where(Appointment.opportunity_id == opportunity_id)
        query = query.order_by(Appointment.starts_at.desc(), Appointment.id)
        return [AgendaRow(*row) for row in self.db.execute(query)]

    def agenda(self, start: datetime, end: datetime, limit: int) -> "list[AgendaRow]":
        query = (
            self._rows()
            .where(Appointment.starts_at >= start, Appointment.starts_at < end)
            .order_by(Appointment.starts_at, Appointment.id)
            .limit(limit)
        )
        return [AgendaRow(*row) for row in self.db.execute(query)]

    def professionals(self) -> "list[Professional]":
        query = select(Professional).where(Professional.organization_id == self.organization_id)
        return [*self.db.scalars(query.order_by(func.lower(Professional.name)))]

    def professional_locked(self, professional_id: uuid.UUID) -> Professional | None:
        """Um de cada vez: ninguém marca no instante em que ele é desativado."""
        return self.db.scalar(
            select(Professional)
            .where(
                Professional.organization_id == self.organization_id,
                Professional.id == professional_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def has_upcoming(self, professional_id: uuid.UUID) -> bool:
        query = select(Appointment.id).where(
            Appointment.organization_id == self.organization_id,
            Appointment.professional_id == professional_id,
            Appointment.status.in_(UPCOMING),
            Appointment.ends_at > func.now(),
        )
        return self.db.scalar(query.limit(1)) is not None

    def _rows(self):
        return (
            select(
                Appointment,
                Professional.name,
                Contact.name,
                Opportunity.title,
                Opportunity.pipeline_id,
                Opportunity.owner_id,
                User.name,
            )
            .join(Professional, Professional.id == Appointment.professional_id)
            .join(Opportunity, Opportunity.id == Appointment.opportunity_id)
            .join(Contact, Contact.id == Opportunity.contact_id)
            .outerjoin(User, User.id == Opportunity.owner_id)
            .where(
                Appointment.organization_id == self.organization_id,
                Appointment.status != AppointmentStatus.CANCELED,
            )
        )
