import uuid
from typing import Annotated

from fastapi import APIRouter, Query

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
    EventOut,
    LoseIn,
    MoveIn,
    NoteIn,
    OperatorOut,
    OpportunityDetailOut,
    OpportunityEditIn,
    OpportunityIn,
    OpportunityOut,
    OwnerIn,
    TaskOut,
)
from app.model import OpportunityStatus
from app.repository.message_repository import MessageRepository
from app.service.opportunity_service import OpportunityService

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Oportunidades"])


@router.get("/operators")
def list_operators(organization: Tenant, _user: Staff, db: Db) -> list[OperatorOut]:
    return [OperatorOut.model_validate(u) for u in OpportunityService(db, organization).operators()]


@router.get("/opportunities")
def list_opportunities(
    organization: Tenant,
    _user: CurrentUser,
    db: Db,
    pipeline_id: uuid.UUID | None = None,
    stage_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    owner_id: uuid.UUID | None = None,
    status: OpportunityStatus | None = None,
    before: Annotated[uuid.UUID | None, Query(description="Último id da página anterior")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[OpportunityOut]:
    filters = {
        "pipeline_id": pipeline_id,
        "stage_id": stage_id,
        "contact_id": contact_id,
        "owner_id": owner_id,
        "status": status,
    }
    cards = OpportunityService(db, organization).list(filters, before=before, limit=limit)
    return [OpportunityOut.of(card) for card in cards]


@router.post("/opportunities", status_code=201)
def create_opportunity(
    organization: ActiveTenant, body: OpportunityIn, user: Commercial, db: Db
) -> OpportunityOut:
    return OpportunityOut.of(OpportunityService(db, organization).create(user, **body.model_dump()))


@router.get("/opportunities/{opportunity_id}")
def get_opportunity(
    organization: Tenant, opportunity_id: uuid.UUID, _user: CurrentUser, db: Db
) -> OpportunityDetailOut:
    card, history, tasks, appointments = OpportunityService(db, organization).view(opportunity_id)
    return OpportunityDetailOut(
        opportunity=OpportunityOut.of(card),
        history=[EventOut.model_validate(e) for e in history],
        tasks=[TaskOut.model_validate(t) for t in tasks],
        appointments=[AgendaOut.of(a) for a in appointments],
        has_messages=MessageRepository(db, organization).any(card.opportunity.contact_id),
    )


@router.put("/opportunities/{opportunity_id}")
def edit_opportunity(
    organization: ActiveTenant,
    opportunity_id: uuid.UUID,
    body: OpportunityEditIn,
    user: Commercial,
    db: Db,
) -> OpportunityOut:
    service = OpportunityService(db, organization)
    return OpportunityOut.of(service.edit(user, opportunity_id, **body.model_dump()))


@router.post("/opportunities/{opportunity_id}/move")
def move_opportunity(
    organization: ActiveTenant, opportunity_id: uuid.UUID, body: MoveIn, user: Commercial, db: Db
) -> OpportunityOut:
    service = OpportunityService(db, organization)
    return OpportunityOut.of(service.move(user, opportunity_id, **body.model_dump()))


@router.post("/opportunities/{opportunity_id}/lose")
def lose_opportunity(
    organization: ActiveTenant,
    opportunity_id: uuid.UUID,
    body: LoseIn,
    user: Commercial,
    db: Db,
    google: GoogleAgenda,
) -> OpportunityOut:
    service = OpportunityService(db, organization)
    lost = OpportunityOut.of(service.lose(user, opportunity_id, body.loss_reason_id))
    google.push()  # a perda desmarca a consulta
    return lost


@router.post("/opportunities/{opportunity_id}/reopen")
def reopen_opportunity(
    organization: ActiveTenant, opportunity_id: uuid.UUID, user: Commercial, db: Db
) -> OpportunityOut:
    return OpportunityOut.of(OpportunityService(db, organization).reopen(user, opportunity_id))


@router.post("/opportunities/{opportunity_id}/notes", status_code=201)
def add_opportunity_note(
    organization: ActiveTenant, opportunity_id: uuid.UUID, body: NoteIn, user: Commercial, db: Db
) -> OpportunityOut:
    service = OpportunityService(db, organization)
    return OpportunityOut.of(service.add_note(user, opportunity_id, body.text))


@router.put("/opportunities/{opportunity_id}/owner")
def set_opportunity_owner(
    organization: ActiveTenant, opportunity_id: uuid.UUID, body: OwnerIn, user: Commercial, db: Db
) -> OpportunityOut:
    service = OpportunityService(db, organization)
    return OpportunityOut.of(service.set_owner(user, opportunity_id, body.owner_id))
