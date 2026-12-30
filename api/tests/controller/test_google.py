import base64
import hashlib
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from app.config import Settings
from app.controller.deps import google_gateway
from app.gateway.google import SCOPES, Google
from app.model import AuditLog, GoogleEvent, GoogleLink
from tests.conftest import HEADERS, as_staff
from tests.controller.test_appointments import (  # noqa: F401
    another,
    at,
    book,
    helena,
    mark,
)
from tests.controller.test_crm import card, funnel, load  # noqa: F401

PRIMARY = "helena@exemplo.com"
REFRESH = "autorizacao-permanente"


class FakeGoogle:
    """O bastante do Google para os testes, com as regras que importam."""

    def __init__(self):
        self.scopes = " ".join(SCOPES)
        self.challenge = ""
        self.busy: list[tuple[str, str]] = []
        self.events: dict[tuple[str, str], dict] = {}
        self.created: list[dict] = []
        self.revoked: list[str] = []
        self.offline = self.refused = self.api_off = False
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.offline:
            raise httpx.ConnectError("fora do ar")
        path = unquote(request.url.path)
        if request.url.host == "oauth":
            return self.oauth(
                path, {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            )
        assert request.headers["authorization"] == "Bearer acesso"
        if self.api_off:
            return failure(403, "accessNotConfigured")
        body = json.loads(request.content or b"{}")
        if path == "/v3/users/me/calendarList":
            items = [
                {"id": "familia", "summary": "Família"},
                {"id": PRIMARY, "summary": "Helena", "primary": True},
            ]
            return ok({"items": items + self.created})
        if path == "/v3/calendars":
            self.created.append({"id": f"anx{len(self.created) + 1}", "summary": body["summary"]})
            return ok(self.created[-1])
        if path == "/v3/freeBusy":
            asked = body["items"][0]["id"]
            rows = [{"start": s, "end": e} for s, e in self.busy]
            return ok({"calendars": {asked: {"busy": rows}}})
        _, _, _, calendar, *rest = path.split("/")
        if calendar not in [c["id"] for c in self.created]:
            return failure(404, "notFound")
        if not rest:
            return ok({"id": calendar})
        key = (calendar, rest[1] if len(rest) > 1 else body["id"])
        if request.method == "POST":
            if key in self.events:
                return failure(409, "duplicate")
        elif key not in self.events:
            return failure(404, "notFound")
        if request.method == "DELETE":
            del self.events[key]
            return httpx.Response(204)
        self.events[key] = body
        return ok(body)

    def oauth(self, path, form):
        if path == "/revoke":
            self.revoked.append(form["token"])
            return ok({})
        assert (form["client_id"], form["client_secret"]) == ("anx", "segredo")
        if self.refused:
            return httpx.Response(400, json={"error": "invalid_grant"})
        if form["grant_type"] == "authorization_code":
            proof = hashlib.sha256(form["code_verifier"].encode()).digest()
            if base64.urlsafe_b64encode(proof).rstrip(b"=").decode() != self.challenge:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return ok({"refresh_token": REFRESH, "scope": self.scopes, "access_token": "acesso"})
        assert form["refresh_token"] == REFRESH
        return ok({"access_token": "acesso", "expires_in": 3600})

    def titles(self):
        return [e["summary"] for e in self.events.values()]


def ok(body):
    return httpx.Response(200, json=body)


def failure(status, reason):
    return httpx.Response(status, json={"error": {"errors": [{"reason": reason}]}})


@pytest.fixture
def google(app):
    fake = FakeGoogle()
    settings = Settings(
        google_client_id="anx",
        google_client_secret="segredo",
        google_oauth_url="http://oauth",
        google_api_url="http://api/v3",
    )
    gateway = Google(settings, httpx.MockTransport(fake))
    app.dependency_overrides[google_gateway] = lambda: gateway
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def place(funnel, helena):  # noqa: F811
    return f"{funnel.url}/professionals/{helena['id']}/google"


@pytest.fixture
def invite(world, place, google):
    def create():
        response = world.manager.post(place)
        assert response.status_code == 201, response.text
        return response.json()["token"]

    return create


@pytest.fixture
def browser(app):
    """O navegador do profissional, que não tem conta."""
    return TestClient(app, headers=HEADERS)


@pytest.fixture
def authorize(browser, google):
    """Vai ao Google e volta."""

    def run(token, client=browser):
        started = browser.post("/google/start", json={"token": token})
        assert started.status_code == 200, started.text
        query = parse_qs(urlsplit(started.json()["url"]).query)
        google.challenge = query["code_challenge"][0]
        return client.post("/google/finish", json={"state": query["state"][0], "code": "4/abc"})

    return run


@pytest.fixture
def connect(invite, authorize, browser):
    def run():
        assert authorize(invite()).status_code == 200
        chosen = browser.post("/google/calendar", json={"calendar_id": PRIMARY})
        assert chosen.status_code == 204, chosen.text

    return run


@pytest.fixture
def state(world, funnel, helena):  # noqa: F811
    def get(client=world.manager):
        found = client.get(f"{funnel.url}/professionals").json()[0]
        return found["google"], found["google_calendar"]

    return get


@pytest.fixture
def see(world, funnel):  # noqa: F811
    def get(client=world.operator, end=24):
        return client.get(f"{funnel.url}/busy", params={"start": at(-15), "end": at(end)})

    return get


def expire(owner_engine, column):
    with owner_engine.begin() as connection:
        connection.execute(update(GoogleLink).values({column: func.now() - timedelta(minutes=1)}))


def test_the_professional_connects_without_an_account(
    world, google, invite, authorize, browser, state, db
):
    assert state() == ("off", None)
    token = invite()
    assert state() == ("waiting", None)
    opened = browser.post("/google/invitation", json={"token": token})
    assert opened.json() == {"organization_name": "Sorriso", "professional_name": "Dra. Helena"}
    calendars = authorize(token)
    assert [c["id"] for c in calendars.json()] == [PRIMARY, "familia"]
    assert state() == ("waiting", None)
    assert browser.post("/google/calendar", json={"calendar_id": "de-outro"}).status_code == 400
    assert browser.post("/google/calendar", json={"calendar_id": PRIMARY}).status_code == 204
    assert state() == ("connected", "Helena")
    # O nome da agenda pode ser um e-mail: só a gestão vê.
    assert state(world.client) == state(world.operator) == ("connected", None)
    assert [c["summary"] for c in google.created] == ["ANX · Sorriso"]
    # Usado, o link não serve mais, nem para escolher outra agenda.
    assert browser.post("/google/start", json={"token": token}).status_code == 404
    assert browser.post("/google/calendar", json={"calendar_id": PRIMARY}).status_code == 409
    as_staff(db)
    actions = db.scalars(select(AuditLog.action).where(AuditLog.action.like("google.%")))
    assert [*actions] == ["google.link_created", "google.connected"]


def test_asks_google_only_for_the_minimum_and_hides_the_secrets(google, invite, browser):
    url = browser.post("/google/start", json={"token": invite()}).json()["url"]
    query = parse_qs(urlsplit(url).query)
    assert query["scope"][0].split() == [
        "https://www.googleapis.com/auth/calendar.freebusy",
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
        "https://www.googleapis.com/auth/calendar.app.created",
    ]
    assert query["redirect_uri"] == ["http://localhost:4200/conectar-agenda/retorno"]
    assert query["access_type"] == ["offline"]
    assert "segredo" not in url


def test_only_who_started_can_finish(app, google, invite, authorize, browser):
    """Quem recebe só o endereço do Google não entrega a agenda a quem o mandou."""
    stranger = TestClient(app, headers=HEADERS)
    assert authorize(invite(), client=stranger).status_code == 409
    assert not google.requests
    assert stranger.post("/google/calendar", json={"calendar_id": PRIMARY}).status_code == 409


def test_a_return_is_used_once_and_links_expire(invite, authorize, browser, google, owner_engine):
    first = invite()
    second = invite()
    for token in (first, "inventado"):
        assert browser.post("/google/invitation", json={"token": token}).status_code == 404
    assert authorize(second).status_code == 200
    again = {"state": browser.cookies["google"], "code": "4/abc"}
    assert browser.post("/google/finish", json=again).status_code == 409
    expire(owner_engine, "state_expires_at")
    assert browser.post("/google/calendar", json={"calendar_id": PRIMARY}).status_code == 409
    expire(owner_engine, "link_expires_at")
    assert browser.post("/google/start", json={"token": second}).status_code == 404


def test_requires_every_permission(google, invite, authorize, state):
    google.scopes = SCOPES[0]
    refused = authorize(invite())
    assert refused.status_code == 400
    assert "todas as permissões" in refused.text
    assert google.revoked == [REFRESH]


def test_an_unfinished_authorization_is_thrown_away(
    google, invite, authorize, see, owner_engine, db
):
    authorize(invite())
    see()
    assert not google.revoked  # ainda pode estar escolhendo
    expire(owner_engine, "state_expires_at")
    see()
    assert google.revoked == [REFRESH]
    as_staff(db)
    assert db.scalar(select(GoogleLink)).refresh_token is None


def test_the_authorization_is_encrypted(connect, owner_engine):
    connect()
    with owner_engine.connect() as connection:
        row = str(connection.execute(text("SELECT * FROM google_links")).one())
    assert REFRESH not in row
    assert PRIMARY not in row
    assert "Helena" not in row


def test_busy_times_appear_and_block_the_slot(google, connect, book, helena, see, world):  # noqa: F811
    connect()
    google.busy = [(at(0), at(1))]
    shown = see().json()
    assert shown["unknown"] == []
    [period] = shown["periods"]
    assert period["professional_id"] == helena["id"]
    assert datetime.fromisoformat(period["starts_at"]) == datetime.fromisoformat(at(0))
    refused = book(starts_at=at(0.75))
    assert refused.status_code == 409
    assert "Google Agenda" in refused.text
    # Encostar no compromisso não é conflito.
    assert book(starts_at=at(1)).status_code == 201
    assert see(world.other_client).status_code == 404
    assert see(end=24 * 60).status_code == 400


def test_rescheduling_also_respects_google(google, connect, book, world, funnel, helena):  # noqa: F811
    connect()
    booked = book().json()
    google.busy = [(at(3), at(4))]
    body = {"professional_id": helena["id"], "minutes": 30, "seen_at": booked["starts_at"]}
    url = f"{funnel.url}/appointments/{booked['id']}"
    assert world.operator.put(url, json=body | {"starts_at": at(3)}).status_code == 409
    assert world.operator.put(url, json=body | {"starts_at": at(5)}).status_code == 200
    [event] = google.events.values()
    assert datetime.fromisoformat(event["start"]["dateTime"]) == datetime.fromisoformat(at(5))


def test_google_offline_does_not_book_in_the_dark(google, connect, book, helena, see):  # noqa: F811
    connect()
    google.offline = True
    assert book().status_code == 503
    assert see().json() == {"periods": [], "unknown": [helena["id"]]}


def test_appointments_reach_google_with_only_the_first_name(
    google,
    connect,
    book,  # noqa: F811
    mark,  # noqa: F811
    card,  # noqa: F811
):
    before = book().json()
    connect()
    # As que já estavam marcadas também vão.
    [event] = google.events.values()
    first, *others = card["contact_name"].split()
    assert event["summary"] == f"Consulta: {first}"
    assert not any(name in json.dumps(event, ensure_ascii=False) for name in others)
    assert card["title"] not in json.dumps(event, ensure_ascii=False)
    assert f"card={card['id']}" in event["description"]
    assert mark(before, "canceled").status_code == 200
    assert google.events == {}


def test_a_lost_opportunity_frees_google(google, connect, book, world, funnel, card):  # noqa: F811
    connect()
    book()
    assert len(google.events) == 1
    reason = world.manager.get(f"{funnel.url}/loss-reasons").json()[0]["id"]
    url = f"{funnel.url}/opportunities/{card['id']}/lose"
    assert world.operator.post(url, json={"loss_reason_id": reason}).status_code == 200
    assert google.events == {}


def test_changing_the_professional_moves_the_event(google, connect, book, world, funnel):  # noqa: F811
    connect()
    booked = book().json()
    caio = world.manager.post(f"{funnel.url}/professionals", json={"name": "Dr. Caio"}).json()
    body = {
        "professional_id": caio["id"],
        "starts_at": at(),
        "minutes": 30,
        "seen_at": booked["starts_at"],
    }
    changed = world.operator.put(f"{funnel.url}/appointments/{booked['id']}", json=body)
    assert changed.status_code == 200
    assert google.events == {}


def test_what_failed_is_sent_later(google, connect, book, mark, see, db):  # noqa: F811
    connect()
    booked = book().json()
    google.offline = True
    # Desmarcar não depende do Google.
    assert mark(booked, "canceled").status_code == 200
    assert len(google.events) == 1
    google.offline = False
    see()
    assert google.events == {}
    as_staff(db)
    assert db.scalar(select(GoogleEvent)) is None


def test_a_deleted_event_comes_back_when_the_time_changes(
    google,
    connect,
    book,  # noqa: F811
    world,
    funnel,  # noqa: F811
    helena,  # noqa: F811
):
    connect()
    booked = book().json()
    google.events.clear()
    body = {
        "professional_id": helena["id"],
        "starts_at": at(2),
        "minutes": 30,
        "seen_at": booked["starts_at"],
    }
    world.operator.put(f"{funnel.url}/appointments/{booked['id']}", json=body)
    assert len(google.events) == 1


def test_access_withdrawn_at_google_asks_to_reconnect(
    google,
    connect,
    book,  # noqa: F811
    state,
    app,
    invite,
    authorize,
    browser,
):
    connect()
    google.refused = True
    app.dependency_overrides[google_gateway]()._tokens.clear()  # a chave de uma hora venceu
    # Não para as vendas: a tela mostra que falta reconectar.
    assert book().status_code == 201
    assert state()[0] == "broken"
    google.refused = False
    token = invite()
    assert state()[0] == "broken"
    assert authorize(token).status_code == 200
    assert browser.post("/google/calendar", json={"calendar_id": PRIMARY}).status_code == 204
    assert state()[0] == "connected"
    assert len(google.created) == 1  # aproveita a agenda ANX que já existe
    assert len(google.events) == 1


def test_our_own_mistake_does_not_disconnect_anyone(google, connect, see, state):
    connect()
    google.api_off = True
    assert len(see().json()["unknown"]) == 1
    assert state()[0] == "connected"


def test_disconnecting_erases_and_revokes(google, connect, world, place, state, see, db):
    connect()
    assert world.manager.post(place).status_code == 409
    google.offline = True
    assert world.manager.delete(place).status_code == 204
    assert state() == ("off", None)
    as_staff(db)
    link = db.scalar(select(GoogleLink))
    assert (link.refresh_token, link.calendar_id) == (None, None)
    google.offline = False
    assert see().json() == {"periods": [], "unknown": []}
    assert world.manager.delete(place).status_code == 404
    connect()
    assert world.manager.delete(place).status_code == 204
    assert google.revoked == [REFRESH]


@pytest.mark.parametrize("who", ["operator", "client"])
def test_only_management_connects(world, place, google, who):
    client = getattr(world, who)
    assert client.post(place).status_code == 403
    assert client.delete(place).status_code == 403


def test_a_link_does_not_reach_a_disabled_clinic(world, invite, browser):
    token = invite()
    url = f"/organizations/{world.sorriso.id}/active"
    assert world.manager.put(url, json={"active": False}).status_code == 200
    assert browser.post("/google/invitation", json={"token": token}).status_code == 404


def test_without_configuration_everything_else_works(world, place, book, state, see):  # noqa: F811
    assert state() == (None, None)
    assert world.manager.post(place).status_code == 503
    assert see().json() == {"periods": [], "unknown": []}
    assert book().status_code == 201


def test_a_busy_answer_without_times_is_not_free(google, connect, book, monkeypatch):  # noqa: F811
    connect()
    original = FakeGoogle.__call__

    def strange(self, request):
        return ok({}) if request.url.path == "/v3/freeBusy" else original(self, request)

    monkeypatch.setattr(FakeGoogle, "__call__", strange)
    assert book().status_code == 503
