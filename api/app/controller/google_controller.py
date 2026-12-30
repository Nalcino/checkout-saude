import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.config import Settings
from app.controller.deps import (
    ActiveTenant,
    Config,
    CurrentUser,
    Db,
    GoogleAgenda,
    GoogleGateway,
    Staff,
    Tenant,
)
from app.controller.schemas import (
    BusyOut,
    DueAt,
    GoogleCalendarIn,
    GoogleCalendarOut,
    GoogleFinishIn,
    GoogleInvitationOut,
    GoogleLinkOut,
    GoogleStartOut,
    GoogleTokenIn,
)
from app.gateway.google import Period
from app.service.google_service import LINK_HOURS, STATE_MINUTES, GoogleConnection

router = APIRouter(tags=["Google Agenda"])
CLINIC = "/organizations/{organization_id}"


@router.get(CLINIC + "/busy")
def get_busy(
    organization: Tenant, start: DueAt, end: DueAt, _user: CurrentUser, google: GoogleAgenda
) -> BusyOut:
    """Horários ocupados no Google dos profissionais conectados, sem os títulos."""
    google.push()  # leva o que tiver falhado antes
    return BusyOut.of(google.busy(Period(start, end)))


@router.post(CLINIC + "/professionals/{professional_id}/google", status_code=201)
def create_google_link(
    organization: ActiveTenant, professional_id: uuid.UUID, user: Staff, google: GoogleAgenda
) -> GoogleLinkOut:
    token = google.create_link(user, professional_id)
    return GoogleLinkOut(token=token, valid_hours=LINK_HOURS)


@router.delete(CLINIC + "/professionals/{professional_id}/google", status_code=204)
def disconnect_google(
    organization: Tenant, professional_id: uuid.UUID, user: Staff, google: GoogleAgenda
) -> None:
    google.disconnect(user, professional_id)


# Abertas a quem recebeu o link, sem conta no CRM.


def connection(db: Db, gateway: GoogleGateway, settings: Config) -> GoogleConnection:
    return GoogleConnection(db, gateway, settings.public_url)


Connection = Annotated[GoogleConnection, Depends(connection)]


def started_here(request: Request, settings: Config) -> str | None:
    return request.cookies.get(settings.google_cookie_name)


StartedHere = Annotated[str | None, Depends(started_here)]


def cookie(settings: Settings) -> dict:
    return {
        "key": settings.google_cookie_name,
        "path": "/",
        "httponly": True,
        "secure": settings.is_production,
        "samesite": "strict",
    }


@router.post("/google/invitation")
def open_invitation(body: GoogleTokenIn, connection: Connection) -> GoogleInvitationOut:
    found = connection.invitation(body.token.get_secret_value())
    return GoogleInvitationOut.model_validate(found)


@router.post("/google/start")
def start(
    body: GoogleTokenIn, connection: Connection, settings: Config, response: Response
) -> GoogleStartOut:
    url, state = connection.begin(body.token.get_secret_value())
    response.set_cookie(**cookie(settings), value=state, max_age=STATE_MINUTES * 60)
    return GoogleStartOut(url=url)


@router.post("/google/finish")
def finish(
    body: GoogleFinishIn, connection: Connection, browser: StartedHere
) -> list[GoogleCalendarOut]:
    found = connection.finish(body.state.get_secret_value(), browser, body.code.get_secret_value())
    return [GoogleCalendarOut.model_validate(c) for c in found]


@router.post("/google/calendar", status_code=204)
def choose_calendar(
    body: GoogleCalendarIn,
    connection: Connection,
    browser: StartedHere,
    settings: Config,
    response: Response,
) -> None:
    connection.choose(browser, body.calendar_id)
    response.delete_cookie(**cookie(settings))
