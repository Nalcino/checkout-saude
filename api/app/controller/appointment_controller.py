import uuid

from fastapi import APIRouter

from app.controller.deps import (
    ActiveTenant,
    Commercial,
    CurrentUser,
    Db,
    GoogleAgenda,
    Staff,
    Tenant,
)
from app.controller.schemas import (
    AgendaOut,
    AppointmentEditIn,
    AppointmentIn,
    AppointmentOut,
    AppointmentStatusIn,
    DueAt,
    ProfessionalEditIn,
    ProfessionalIn,
    ProfessionalOut,
)
from app.model import GoogleLink, Professional, User
from app.service.appointment_service import AppointmentService
from app.service.google_service import GoogleService
from app.service.permissions import STAFF

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Agenda"])


def professional_out(
    professional: Professional, link: GoogleLink | None, google: GoogleService, user: User
) -> ProfessionalOut:
    staff = user.role in STAFF
    return ProfessionalOut.of(professional, link, enabled=google.gateway is not None, staff=staff)


@router.get("/professionals")
def list_professionals(
    organization: Tenant, user: CurrentUser, db: Db, google: GoogleAgenda
) -> list[ProfessionalOut]:
    found = AppointmentService(db, organization, google).professionals()
    links = google.links.links()
    return [professional_out(p, links.get(p.id), google, user) for p in found]


@router.post("/professionals", status_code=201)
def create_professional(
    organization: ActiveTenant, body: ProfessionalIn, user: Staff, db: Db, google: GoogleAgenda
) -> ProfessionalOut:
    service = AppointmentService(db, organization, google)
    saved = service.save_professional(user, None, name=body.name, active=True)
    return professional_out(saved, None, google, user)


@router.put("/professionals/{professional_id}")
def edit_professional(
    organization: ActiveTenant,
    professional_id: uuid.UUID,
    body: ProfessionalEditIn,
    user: Staff,
    db: Db,
    google: GoogleAgenda,
) -> ProfessionalOut:
    service = AppointmentService(db, organization, google)
    saved = service.save_professional(user, professional_id, name=body.name, active=body.active)
    return professional_out(saved, google.links.get(professional_id), google, user)


@router.get("/appointments")
def get_agenda(
    organization: Tenant, start: DueAt, end: DueAt, _user: CurrentUser, db: Db, google: GoogleAgenda
) -> list[AgendaOut]:
    """Inclui o início e exclui o fim. As canceladas ficam de fora."""
    service = AppointmentService(db, organization, google)
    return [AgendaOut.of(row) for row in service.agenda(start, end)]


@router.post("/opportunities/{opportunity_id}/appointments", status_code=201)
def book_appointment(
    organization: ActiveTenant,
    opportunity_id: uuid.UUID,
    body: AppointmentIn,
    user: Commercial,
    db: Db,
    google: GoogleAgenda,
) -> AppointmentOut:
    service = AppointmentService(db, organization, google)
    booked = service.book(user, opportunity_id, **body.model_dump())
    google.push()
    return AppointmentOut.model_validate(booked)


@router.put("/appointments/{appointment_id}")
def reschedule_appointment(
    organization: ActiveTenant,
    appointment_id: uuid.UUID,
    body: AppointmentEditIn,
    user: Commercial,
    db: Db,
    google: GoogleAgenda,
) -> AppointmentOut:
    service = AppointmentService(db, organization, google)
    changed = service.reschedule(user, appointment_id, **body.model_dump())
    google.push()
    return AppointmentOut.model_validate(changed)


@router.put("/appointments/{appointment_id}/status")
def set_appointment_status(
    organization: ActiveTenant,
    appointment_id: uuid.UUID,
    body: AppointmentStatusIn,
    user: Commercial,
    db: Db,
    google: GoogleAgenda,
) -> AppointmentOut:
    service = AppointmentService(db, organization, google)
    changed = service.set_status(user, appointment_id, **body.model_dump())
    google.push()
    return AppointmentOut.model_validate(changed)
