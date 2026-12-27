import uuid

from fastapi import APIRouter

from app.controller.deps import CurrentUser, Db, Staff
from app.controller.schemas import ActiveIn, OrganizationIn, OrganizationOut
from app.service.organization_service import OrganizationService

router = APIRouter(prefix="/organizations", tags=["Clínicas"])


@router.get("")
def list_organizations(_user: CurrentUser, db: Db) -> list[OrganizationOut]:
    return [OrganizationOut.model_validate(o) for o in OrganizationService(db).list()]


@router.post("", status_code=201)
def create_organization(body: OrganizationIn, actor: Staff, db: Db) -> OrganizationOut:
    return OrganizationOut.model_validate(OrganizationService(db).create(actor, body.name))


@router.get("/{organization_id}")
def get_organization(organization_id: uuid.UUID, _user: CurrentUser, db: Db) -> OrganizationOut:
    return OrganizationOut.model_validate(OrganizationService(db).get(organization_id))


@router.put("/{organization_id}")
def rename_organization(
    organization_id: uuid.UUID, body: OrganizationIn, actor: Staff, db: Db
) -> OrganizationOut:
    organization = OrganizationService(db).rename(actor, organization_id, body.name)
    return OrganizationOut.model_validate(organization)


@router.put("/{organization_id}/active")
def set_organization_active(
    organization_id: uuid.UUID, body: ActiveIn, actor: Staff, db: Db
) -> OrganizationOut:
    organization = OrganizationService(db).set_active(actor, organization_id, body.active)
    return OrganizationOut.model_validate(organization)
