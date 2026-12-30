import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.controller.deps import (
    ActiveTenant,
    BearerToken,
    Commercial,
    Db,
    Staff,
    Tenant,
    WhatsAppGateway,
)
from app.controller.intake_controller import source_out
from app.controller.schemas import (
    ConversationOut,
    MessageIn,
    MessageOut,
    QrCodeOut,
    WhatsAppIn,
    WhatsAppOut,
    WhatsAppStateOut,
)
from app.gateway.evolution_events import parse
from app.model import LeadSource
from app.service.lead_source_service import Kind, LeadSourceService, authenticate
from app.service.whatsapp_service import WhatsAppService

router = APIRouter(tags=["WhatsApp"])


@router.get("/organizations/{organization_id}/whatsapp")
def get_whatsapp(
    organization: Tenant, _user: Staff, db: Db, gateway: WhatsAppGateway
) -> WhatsAppOut:
    status = WhatsAppService(db, organization, gateway).status()
    source = status.source
    return WhatsAppOut(
        state=status.connection.state,
        phone=status.connection.phone,
        source=source_out(LeadSourceService(db, organization), source) if source else None,
        unidentified=status.unidentified,
    )


@router.get("/organizations/{organization_id}/whatsapp/state")
def get_whatsapp_state(
    organization: Tenant, _user: Commercial, db: Db, gateway: WhatsAppGateway
) -> WhatsAppStateOut:
    """Só o sinal, para quem atende. O número e o QR code continuam restritos à gestão."""
    return WhatsAppStateOut(up=WhatsAppService(db, organization, gateway).is_up())


@router.put("/organizations/{organization_id}/whatsapp", status_code=204)
def connect_whatsapp(
    organization: ActiveTenant, body: WhatsAppIn, user: Staff, db: Db, gateway: WhatsAppGateway
) -> None:
    WhatsAppService(db, organization, gateway).connect(user, **body.model_dump())


@router.post("/organizations/{organization_id}/whatsapp/qr")
def get_whatsapp_qr_code(
    organization: ActiveTenant, user: Staff, db: Db, gateway: WhatsAppGateway
) -> QrCodeOut:
    state, image = WhatsAppService(db, organization, gateway).qr_code(user)
    return QrCodeOut(state=state, image=image)


@router.delete("/organizations/{organization_id}/whatsapp", status_code=204)
def disconnect_whatsapp(
    organization: Tenant, user: Staff, db: Db, gateway: WhatsAppGateway
) -> None:
    WhatsAppService(db, organization, gateway).disconnect(user)


@router.get("/organizations/{organization_id}/opportunities/{opportunity_id}/messages")
def get_conversation(
    organization: Tenant,
    opportunity_id: uuid.UUID,
    user: Commercial,
    db: Db,
    gateway: WhatsAppGateway,
    limit: Annotated[int, Query(ge=1, le=1000)] = 50,
) -> ConversationOut:
    found = WhatsAppService(db, organization, gateway).conversation(user, opportunity_id, limit)
    messages = []
    for message, sender in found.messages:
        item = MessageOut.model_validate(message)
        item.sender_name = sender
        messages.append(item)
    return ConversationOut(messages=messages, more=found.more, blocked=found.blocked)


@router.post(
    "/organizations/{organization_id}/opportunities/{opportunity_id}/messages", status_code=201
)
def send_message(
    organization: ActiveTenant,
    opportunity_id: uuid.UUID,
    body: MessageIn,
    user: Commercial,
    db: Db,
    gateway: WhatsAppGateway,
) -> MessageOut:
    service = WhatsAppService(db, organization, gateway)
    out = MessageOut.model_validate(service.send(user, opportunity_id, **body.model_dump()))
    out.sender_name = user.name
    return out


def whatsapp_source(db: Db, credentials: BearerToken) -> LeadSource:
    return authenticate(db, credentials.credentials if credentials else None, Kind.WHATSAPP)


@router.post("/whatsapp/events")
def receive_event(
    source: Annotated[LeadSource, Depends(whatsapp_source)], body: dict[str, Any], db: Db
) -> dict:
    """Chamada pela Evolution. O que não interessa também recebe 200, para ela não repetir."""
    service = WhatsAppService(db, source.organization_id, None)
    service.receive(source, parse(body, datetime.now(UTC)))
    return {"status": "recebido"}
