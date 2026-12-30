import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import PlainTextResponse

from app.controller.deps import ActiveTenant, Config, Db, MetaGateway, Staff, Tenant
from app.controller.intake_controller import source_out
from app.controller.schemas import MetaIn, MetaOut, MetaPageOut, RecoveryOut
from app.gateway.meta import is_signed, parse
from app.model.errors import UnauthenticatedError, UnavailableError
from app.service.lead_source_service import LeadSourceService
from app.service.meta_service import MetaService, deliver

router = APIRouter(tags=["Meta Lead Ads"])


@router.get("/organizations/{organization_id}/meta")
def get_meta(organization: Tenant, _user: Staff, db: Db, gateway: MetaGateway) -> MetaOut:
    status = MetaService(db, organization, gateway).status()
    source = status.source
    return MetaOut(
        state=status.state,
        page_id=source.page_id if source else None,
        page_name=source.page_name if source else None,
        source=source_out(LeadSourceService(db, organization), source) if source else None,
        unreadable=status.unreadable,
    )


@router.get("/organizations/{organization_id}/meta/pages")
def list_meta_pages(
    organization: ActiveTenant, _user: Staff, db: Db, gateway: MetaGateway
) -> list[MetaPageOut]:
    pages = MetaService(db, organization, gateway).pages()
    return [MetaPageOut.model_validate(page) for page in pages]


@router.put("/organizations/{organization_id}/meta", status_code=204)
def connect_meta(
    organization: ActiveTenant, body: MetaIn, user: Staff, db: Db, gateway: MetaGateway
) -> None:
    MetaService(db, organization, gateway).connect(user, **body.model_dump())


@router.delete("/organizations/{organization_id}/meta", status_code=204)
def disconnect_meta(organization: Tenant, user: Staff, db: Db, gateway: MetaGateway) -> None:
    MetaService(db, organization, gateway).disconnect(user)


@router.post("/organizations/{organization_id}/meta/recover")
def recover_leads(
    organization: ActiveTenant, user: Staff, db: Db, gateway: MetaGateway
) -> RecoveryOut:
    """Busca os leads dos últimos 7 dias que não chegaram."""
    return RecoveryOut.model_validate(MetaService(db, organization, gateway).recover(user))


@router.get("/meta/events", response_class=PlainTextResponse)
def confirm_address(
    settings: Config,
    challenge: Annotated[str, Query(alias="hub.challenge", pattern=r"^[0-9]{1,30}$")] = "0",
    token: Annotated[str, Query(alias="hub.verify_token", max_length=200)] = "",
) -> str:
    """A Meta confere, uma vez, se este endereço é mesmo nosso."""
    expected = settings.meta_verify_token.get_secret_value()
    if not settings.meta_enabled or not hmac.compare_digest(expected.encode(), token.encode()):
        raise UnauthenticatedError("Código de verificação inválido")
    return challenge


async def signed_body(
    request: Request,
    settings: Config,
    signature: Annotated[str | None, Header(alias="X-Hub-Signature-256")] = None,
) -> bytes:
    """A assinatura é do corpo exato: é conferida antes de interpretar qualquer coisa."""
    body = await request.body()
    secret = settings.meta_app_secret.get_secret_value()
    if not settings.meta_enabled or not is_signed(secret, body, signature):
        raise UnauthenticatedError("Assinatura inválida")
    return body


@router.post("/meta/events")
def receive_leads(
    body: Annotated[bytes, Depends(signed_body)], db: Db, gateway: MetaGateway
) -> dict:
    """Aviso de lead novo. Qualquer resposta que não seja 200 faz a Meta tentar de novo."""
    if gateway and not deliver(db, gateway, parse(body)):
        raise UnavailableError("Parte dos leads não foi recebida")
    return {"status": "recebido"}
