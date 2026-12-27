import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from app.controller.deps import ActiveTenant, Db, Staff, Tenant
from app.controller.errors import row_message
from app.controller.schemas import (
    ActiveIn,
    ImportIn,
    ImportRow,
    LeadIn,
    LeadOwnersIn,
    LeadSourceCreatedOut,
    LeadSourceIn,
    LeadSourceOut,
    LeadTokenOut,
    RowResultOut,
)
from app.model import LeadSource
from app.service.intake_service import IntakeService, Lead
from app.service.lead_source_service import LeadSourceService, authenticate

router = APIRouter(tags=["Entrada de leads"])


def _out(service: LeadSourceService, source: LeadSource) -> LeadSourceOut:
    return LeadSourceOut(
        id=source.id,
        name=source.name,
        pipeline_id=source.pipeline_id,
        active=source.active,
        last_received_at=source.last_received_at,
        owner_ids=service.owner_ids(source),
    )


def _row(raw: dict) -> Lead | str:
    try:
        return Lead(**ImportRow.model_validate(raw).model_dump())
    except ValidationError as error:
        return row_message(error.errors())


@router.post("/organizations/{organization_id}/imports")
def import_contacts(
    organization: ActiveTenant, body: ImportIn, user: Staff, db: Db
) -> list[RowResultOut]:
    """Um lote da planilha. A resposta traz o resultado de cada linha, na mesma ordem."""
    results = IntakeService(db, organization).import_rows(
        user,
        pipeline_id=body.pipeline_id,
        source=body.source,
        owner_ids=body.owner_ids,
        rows=[_row(raw) for raw in body.rows],
    )
    return [RowResultOut.model_validate(r) for r in results]


@router.get("/organizations/{organization_id}/lead-sources")
def list_lead_sources(organization: Tenant, _user: Staff, db: Db) -> list[LeadSourceOut]:
    service = LeadSourceService(db, organization)
    return [_out(service, source) for source in service.list()]


@router.post("/organizations/{organization_id}/lead-sources", status_code=201)
def create_lead_source(
    organization: ActiveTenant, body: LeadSourceIn, user: Staff, db: Db
) -> LeadSourceCreatedOut:
    service = LeadSourceService(db, organization)
    source, token = service.create(user, **body.model_dump())
    return LeadSourceCreatedOut(source=_out(service, source), token=token)


@router.put("/organizations/{organization_id}/lead-sources/{source_id}/active")
def set_lead_source_active(
    organization: Tenant, source_id: uuid.UUID, body: ActiveIn, user: Staff, db: Db
) -> LeadSourceOut:
    service = LeadSourceService(db, organization)
    return _out(service, service.set_active(user, source_id, body.active))


@router.put("/organizations/{organization_id}/lead-sources/{source_id}/owners")
def set_lead_source_owners(
    organization: ActiveTenant, source_id: uuid.UUID, body: LeadOwnersIn, user: Staff, db: Db
) -> LeadSourceOut:
    service = LeadSourceService(db, organization)
    return _out(service, service.set_owners(user, source_id, body.owner_ids))


@router.post("/organizations/{organization_id}/lead-sources/{source_id}/token", status_code=201)
def renew_lead_source_token(
    organization: Tenant, source_id: uuid.UUID, user: Staff, db: Db
) -> LeadTokenOut:
    return LeadTokenOut(token=LeadSourceService(db, organization).renew_token(user, source_id))


def lead_source(
    db: Db,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> LeadSource:
    return authenticate(db, credentials.credentials if credentials else None)


@router.post("/leads", status_code=202)
def receive_lead(source: Annotated[LeadSource, Depends(lead_source)], body: LeadIn, db: Db) -> dict:
    """Para sistemas externos. A resposta não diz se o contato já existia."""
    IntakeService(db, source.organization_id).receive(source, body.lead(), body.external_id)
    return {"status": "recebido"}
