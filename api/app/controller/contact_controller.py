import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.controller.deps import ActiveTenant, Commercial, CurrentUser, Db, Tenant
from app.controller.schemas import ConsentIn, ContactIn, ContactOut, ContactSearchIn
from app.service.contact_service import ContactService

router = APIRouter(prefix="/organizations/{organization_id}/contacts", tags=["Contatos"])


@router.get("")
def list_contacts(
    organization: Tenant,
    user: CurrentUser,
    db: Db,
    before: Annotated[uuid.UUID | None, Query(description="Último id da página anterior")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ContactOut]:
    contacts = ContactService(db, organization).list(user, before=before, limit=limit)
    return [ContactOut.model_validate(c) for c in contacts]


@router.post("", status_code=201)
def create_contact(
    organization: ActiveTenant, body: ContactIn, user: Commercial, db: Db
) -> ContactOut:
    contact = ContactService(db, organization).create(user, **body.model_dump())
    return ContactOut.model_validate(contact)


@router.post("/search")
def search_contacts(
    organization: Tenant, body: ContactSearchIn, user: CurrentUser, db: Db
) -> list[ContactOut]:
    contacts = ContactService(db, organization).search(user, **body.model_dump())
    return [ContactOut.model_validate(c) for c in contacts]


@router.get("/{contact_id}")
def get_contact(
    organization: Tenant, contact_id: uuid.UUID, user: CurrentUser, db: Db
) -> ContactOut:
    return ContactOut.model_validate(ContactService(db, organization).view(user, contact_id))


@router.put("/{contact_id}")
def edit_contact(
    organization: ActiveTenant, contact_id: uuid.UUID, body: ContactIn, user: Commercial, db: Db
) -> ContactOut:
    contact = ContactService(db, organization).edit(user, contact_id, **body.model_dump())
    return ContactOut.model_validate(contact)


@router.put("/{contact_id}/consent")
def set_contact_consent(
    organization: ActiveTenant, contact_id: uuid.UUID, body: ConsentIn, user: Commercial, db: Db
) -> ContactOut:
    contact = ContactService(db, organization).set_consent(user, contact_id, body.consent)
    return ContactOut.model_validate(contact)
