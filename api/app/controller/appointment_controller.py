import uuid

from fastapi import APIRouter

from app.controller.deps import ActiveTenant, Commercial, CurrentUser, Db, Staff, Tenant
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
from app.service.appointment_service import AppointmentService

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Agenda"])


@router.get("/professionals")
def list_professionals(organization: Tenant, _user: CurrentUser, db: Db) -> list[ProfessionalOut]:
    found = AppointmentService(db, organization).professionals()
    return [ProfessionalOut.model_validate(p) for p in found]


@router.post("/professionals", status_code=201)
def create_professional(
    organization: ActiveTenant, body: ProfessionalIn, user: Staff, db: Db
) -> ProfessionalOut:
    service = AppointmentService(db, organization)
    return ProfessionalOut.model_validate(
        service.save_professional(user, None, name=body.name, active=True)
    )


@router.put("/professionals/{professional_id}")
def edit_professional(
    organization: ActiveTenant,
    professional_id: uuid.UUID,
    body: ProfessionalEditIn,
    user: Staff,
    db: Db,
) -> ProfessionalOut:
    service = AppointmentService(db, organization)
    return ProfessionalOut.model_validate(
        service.save_professional(user, professional_id, name=body.name, active=body.active)
    )


@router.get("/appointments")
def get_agenda(
    organization: Tenant, start: DueAt, end: DueAt, _user: CurrentUser, db: Db
) -> list[AgendaOut]:
    """Inclui o início e exclui o fim. As canceladas ficam de fora."""
    return [AgendaOut.of(row) for row in AppointmentService(db, organization).agenda(start, end)]


@router.post("/opportunities/{opportunity_id}/appointments", status_code=201)
def book_appointment(
    organization: ActiveTenant,
    opportunity_id: uuid.UUID,
    body: AppointmentIn,
    user: Commercial,
    db: Db,
) -> AppointmentOut:
    service = AppointmentService(db, organization)
    return AppointmentOut.model_validate(service.book(user, opportunity_id, **body.model_dump()))


@router.put("/appointments/{appointment_id}")
def reschedule_appointment(
    organization: ActiveTenant,
    appointment_id: uuid.UUID,
    body: AppointmentEditIn,
    user: Commercial,
    db: Db,
) -> AppointmentOut:
    service = AppointmentService(db, organization)
    return AppointmentOut.model_validate(
        service.reschedule(user, appointment_id, **body.model_dump())
    )


@router.put("/appointments/{appointment_id}/status")
def set_appointment_status(
    organization: ActiveTenant,
    appointment_id: uuid.UUID,
    body: AppointmentStatusIn,
    user: Commercial,
    db: Db,
) -> AppointmentOut:
    service = AppointmentService(db, organization)
    return AppointmentOut.model_validate(
        service.set_status(user, appointment_id, **body.model_dump())
    )
