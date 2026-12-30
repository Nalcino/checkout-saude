import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.model import (
    Appointment,
    AppointmentStatus,
    Contact,
    GoogleEvent,
    GoogleLink,
    GoogleStatus,
    Opportunity,
    Professional,
)


@dataclass(frozen=True)
class Missing:
    """Consulta que o Google ainda não mostra, ou mostra no horário antigo."""

    appointment: Appointment
    contact_name: str = field(repr=False)
    pipeline_id: uuid.UUID
    event: GoogleEvent | None


class GoogleRepository:
    def __init__(self, db: Session, organization_id: uuid.UUID):
        self.db = db
        self.organization_id = organization_id

    def links(self) -> dict[uuid.UUID, GoogleLink]:
        query = select(GoogleLink).where(GoogleLink.organization_id == self.organization_id)
        return {link.professional_id: link for link in self.db.scalars(query)}

    def connected(self) -> list[GoogleLink]:
        query = self._links().join(Professional, Professional.id == GoogleLink.professional_id)
        query = query.where(Professional.active, GoogleLink.status == GoogleStatus.CONNECTED)
        return [*self.db.scalars(query.order_by(GoogleLink.professional_id))]

    def get(self, professional_id: uuid.UUID, *, lock: bool = False) -> GoogleLink | None:
        query = self._links().where(GoogleLink.professional_id == professional_id)
        if lock:
            query = query.with_for_update()
        return self.db.scalar(query.execution_options(populate_existing=True))

    def claim(self, professional_id: uuid.UUID) -> GoogleLink | None:
        """None se outra requisição já está enviando as consultas deste profissional."""
        return self.db.scalar(
            self._links()
            .where(
                GoogleLink.professional_id == professional_id,
                GoogleLink.status == GoogleStatus.CONNECTED,
            )
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )

    def abandoned(self, now: datetime) -> list[GoogleLink]:
        """Quem autorizou no Google e nunca escolheu a agenda."""
        query = self._links().where(
            GoogleLink.refresh_token.is_not(None),
            GoogleLink.status.in_([GoogleStatus.WAITING, GoogleStatus.BROKEN]),
            GoogleLink.state_expires_at < now,
        )
        return [*self.db.scalars(query.with_for_update(skip_locked=True))]

    def missing(self, professional_id: uuid.UUID, now: datetime, limit: int) -> list[Missing]:
        same = and_(
            GoogleEvent.appointment_id == Appointment.id,
            GoogleEvent.professional_id == Appointment.professional_id,
        )
        query = (
            select(Appointment, Contact.name, Opportunity.pipeline_id, GoogleEvent)
            .join(Opportunity, Opportunity.id == Appointment.opportunity_id)
            .join(Contact, Contact.id == Opportunity.contact_id)
            .outerjoin(GoogleEvent, same)
            .where(
                Appointment.organization_id == self.organization_id,
                Appointment.professional_id == professional_id,
                Appointment.status != AppointmentStatus.CANCELED,
                Appointment.ends_at > now,
                or_(
                    GoogleEvent.appointment_id.is_(None),
                    GoogleEvent.starts_at != Appointment.starts_at,
                    GoogleEvent.ends_at != Appointment.ends_at,
                ),
            )
            .order_by(Appointment.starts_at)
            .limit(limit)
            .execution_options(populate_existing=True)
        )
        return [Missing(*row) for row in self.db.execute(query)]

    def leftover(self, professional_id: uuid.UUID, limit: int) -> list[GoogleEvent]:
        """O que o Google ainda mostra de consultas desmarcadas ou passadas a outro profissional."""
        query = (
            select(GoogleEvent)
            .join(Appointment, Appointment.id == GoogleEvent.appointment_id)
            .where(
                GoogleEvent.organization_id == self.organization_id,
                GoogleEvent.professional_id == professional_id,
                or_(
                    Appointment.status == AppointmentStatus.CANCELED,
                    Appointment.professional_id != professional_id,
                ),
            )
            .limit(limit)
        )
        return [*self.db.scalars(query)]

    def _links(self):
        return select(GoogleLink).where(GoogleLink.organization_id == self.organization_id)


def by_hash(db: Session, column, value: str) -> GoogleLink | None:
    """Antes de saber a clínica: o banco só mostra a linha dona deste código."""
    return db.scalar(select(GoogleLink).where(column == value))
