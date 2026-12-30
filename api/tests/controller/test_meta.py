import hashlib
import hmac
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import security
from app.config import Settings, get_settings
from app.controller.deps import meta_gateway
from app.gateway.meta import Meta
from app.service import meta_service
from tests.conftest import as_staff
from tests.controller.test_crm import funnel, load  # noqa: F401

SECRET, VERIFY, TOKEN = "s" * 32, "v" * 32, "t" * 32
PAGE, OTHER = "1001", "1002"
NOW = datetime.now(UTC).replace(microsecond=0)


class FakeMeta:
    """Responde como a Graph API e guarda o que recebeu."""

    def __init__(self):
        self.pages = {PAGE: "Clínica Sorriso", OTHER: "Clínica Pele"}
        self.subscribed: set[str] = set()
        self.leads: dict[str, dict] = {}
        self.failure: httpx.Response | Exception | None = None
        self.broken: set[str] = set()
        self.reads: list[str] = []

    def add(self, lead_id="1", *, page=PAGE, at=NOW, phone="+5511955550143", **answers):
        fields = {"full_name": "José Lima", "phone_number": phone} | answers
        self.leads[lead_id] = {
            "page": page,
            "id": lead_id,
            "created_time": at.strftime("%Y-%m-%dT%H:%M:%S+0000"),
            "form_id": f"9{page}",
            "campaign_name": "Verão",
            "field_data": [{"name": k, "values": [v]} for k, v in fields.items() if v],
        }
        return lead_id

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if isinstance(self.failure, Exception):
            raise self.failure
        if self.failure:
            return self.failure
        params = dict(request.url.params)
        token = request.headers["Authorization"].removeprefix("Bearer ")
        assert token not in str(request.url)
        proof = hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()
        assert params["appsecret_proof"] == proof
        path = request.url.path.removeprefix("/v1/")
        if path == "me/accounts":
            assert token == TOKEN
            # Duas partes, para exercitar a continuação.
            rows = [{"id": i, "name": n} for i, n in self.pages.items()]
            start = int(params.get("after", 0))
            paging = {"cursors": {"after": str(start + 1)}}
            if start + 1 < len(rows):
                paging["next"] = "https://outro.lugar/roubo"
            return self.ok({"data": rows[start : start + 1], "paging": paging})
        if path in self.pages:
            assert token == TOKEN
            return self.ok({"id": path, "access_token": f"page-{path}"})
        page = token.removeprefix("page-")
        if path == f"{page}/subscribed_apps":
            if request.method == "GET":
                app = {"id": "77", "subscribed_fields": ["leadgen"]}
                return self.ok({"data": [app] if page in self.subscribed else []})
            if request.method == "POST":
                self.subscribed.add(page)
            else:
                self.subscribed.discard(page)
            return self.ok({"success": True})
        if path == f"{page}/leadgen_forms":
            return self.ok({"data": [{"id": f"9{page}", "name": "Clareamento"}]})
        if path == f"9{page}":
            return self.ok({"id": path, "name": "Clareamento"})
        if path == f"9{page}/leads":
            [rule] = json.loads(params["filtering"])
            rows = [
                row
                for row in self.leads.values()
                if row["page"] == page
                and datetime.fromisoformat(row["created_time"]).timestamp() > rule["value"]
            ]
            return self.ok({"data": rows})
        self.reads.append(path)
        if path in self.broken or self.leads.get(path, {}).get("page") != page:
            return httpx.Response(400, json={"error": {"code": 100}})
        return self.ok(self.leads[path])

    @staticmethod
    def ok(body):
        return httpx.Response(200, json=body)


@pytest.fixture
def meta(app):
    fake = FakeMeta()
    settings = Settings(
        meta_app_id="77",
        meta_app_secret=SECRET,
        meta_verify_token=VERIFY,
        meta_token=TOKEN,
        meta_url="http://meta/v1",
    )
    gateway = Meta(settings, httpx.MockTransport(fake))
    app.dependency_overrides[meta_gateway] = lambda: gateway
    app.dependency_overrides[get_settings] = lambda: settings
    yield fake
    app.dependency_overrides.clear()


def link(world, funnel, page=PAGE, **changes):  # noqa: F811
    body = {"page_id": page, "pipeline_id": funnel.id} | changes
    return world.manager.put(f"{funnel.url}/meta", json=body)


@pytest.fixture
def linked(world, funnel, meta):  # noqa: F811
    response = link(world, funnel)
    assert response.status_code == 204, response.text
    return meta


@pytest.fixture
def notify(app):
    """Um aviso assinado, como a Meta manda."""
    external = TestClient(app)

    def do(*leads, page=PAGE, secret=SECRET, body=None, signature=None):
        changes = [
            {"field": "leadgen", "value": {"leadgen_id": int(i), "page_id": int(p)}}
            for i, p in (x if isinstance(x, tuple) else (x, page) for x in leads)
        ]
        payload = {"object": "page", "entry": [{"id": page, "changes": changes}]}
        raw = body if body is not None else json.dumps(payload).encode()
        digest = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        headers = {"X-Hub-Signature-256": signature or f"sha256={digest}"}
        return external.post("/meta/events", content=raw, headers=headers)

    return do


@pytest.fixture
def cards(world, funnel):  # noqa: F811
    return lambda: world.manager.get(f"{funnel.url}/opportunities").json()


def test_a_page_is_linked_and_its_lead_enters_the_board(world, funnel, meta, notify, cards):  # noqa: F811
    url = f"{funnel.url}/meta"
    assert world.manager.get(url).json()["state"] == "disconnected"
    pages = world.manager.get(f"{url}/pages").json()
    assert pages == [{"id": OTHER, "name": "Clínica Pele"}, {"id": PAGE, "name": "Clínica Sorriso"}]
    operator = world.manager.get(f"{funnel.url}/operators").json()[0]
    assert link(world, funnel, owner_ids=[operator["id"]]).status_code == 204
    assert meta.subscribed == {PAGE}
    status = world.manager.get(url).json()
    assert (status["state"], status["page_name"]) == ("connected", "Clínica Sorriso")

    pedido = NOW - timedelta(minutes=5)
    meta.add(at=pedido, período="À tarde")
    for _ in range(2):  # a Meta pode repetir o aviso
        assert notify("1").status_code == 200
    [card] = cards()
    assert (card["contact_name"], card["title"]) == ("José Lima", "Clareamento")
    assert (card["source"], card["owner_id"]) == ("Facebook e Instagram", operator["id"])
    # O prazo conta de quando a pessoa pediu contato, e não de quando o aviso chegou.
    assert card["next_task"]["sla_minutes"] == 20
    assert datetime.fromisoformat(card["next_task"]["due_at"]) == pedido + timedelta(minutes=20)
    detail = world.operator.get(f"{funnel.url}/opportunities/{card['id']}").json()
    assert "Campanha: Verão\nPeríodo: À tarde" in [e["note"] for e in detail["history"]]
    assert meta.reads == ["1"]
    # Tem a própria tela: não aparece entre as integrações por código.
    assert world.manager.get(f"{funnel.url}/lead-sources").json() == []


@pytest.mark.parametrize(
    "forged",
    [
        {"secret": "x" * 32},
        {"signature": "sha256="},
        {"signature": "sha1=abc"},
        {"signature": "sha256=" + "0" * 64},
    ],
)
def test_a_forged_notice_is_refused(linked, notify, cards, forged):
    linked.add()
    assert notify("1", **forged).status_code == 401
    assert (cards(), linked.reads) == ([], [])


def test_the_signature_covers_the_exact_body(app, linked):
    body = b'{"object": "page"}'
    digest = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    client = TestClient(app)
    headers = {"X-Hub-Signature-256": f"sha256={digest}"}
    assert client.post("/meta/events", content=body, headers=headers).status_code == 200
    assert client.post("/meta/events", content=body + b" ", headers=headers).status_code == 401
    assert client.post("/meta/events", content=body).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"[]",
        b"x",
        b"[" * 50_000,
        b'{"object":"page","entry":[null,{"changes":7},{"changes":[{"field":"feed"}]}]}',
        b'{"object":"page","entry":[{"changes":[{"field":"leadgen","value":'
        b'{"page_id":"1001","leadgen_id":"../me"}}]}]}',
    ],
)
def test_strange_notices_are_ignored(linked, notify, body):
    assert notify(body=body).status_code == 200
    assert linked.reads == []


def test_the_address_is_confirmed_only_with_the_right_code(app, meta):
    def ask(token, challenge="123"):
        params = {"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": challenge}
        return TestClient(app).get("/meta/events", params=params)

    assert (ask(VERIFY).status_code, ask(VERIFY).text) == (200, "123")
    assert ask("errado").status_code == 401
    assert ask(VERIFY, "<script>").status_code == 400


def test_each_page_reaches_only_its_clinic(world, funnel, linked, notify, cards):  # noqa: F811
    pele = load(world.manager, f"/organizations/{world.pele.id}")
    assert link(world, pele).status_code == 409  # a página já é da outra clínica
    assert link(world, pele, OTHER).status_code == 204
    linked.add("1")
    linked.add("2", page=OTHER, full_name="Rita")
    assert notify("1", ("2", OTHER), ("3", "5555")).status_code == 200
    assert [c["contact_name"] for c in cards()] == ["José Lima"]
    others = world.manager.get(f"{pele.url}/opportunities").json()
    assert [c["contact_name"] for c in others] == ["Rita"]
    # Um aviso que troca a página não puxa o lead da outra clínica.
    linked.add("4", page=OTHER)
    assert notify("4").status_code == 503
    assert len(cards()) == 1


def test_the_page_number_does_not_open_the_other_entrances(app, linked):
    """O número da página é público. Nem ele nem o código interno servem como credencial."""
    client = TestClient(app)
    lead = {"name": "Falso", "phone": "11955550199"}
    for token in (PAGE, security.page_code(PAGE)):
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/leads", json=lead, headers=headers).status_code == 401
        assert client.post("/whatsapp/events", json={}, headers=headers).status_code == 401


def test_a_failure_asks_for_a_resend_without_holding_the_others(world, linked, notify, cards):
    linked.add("1", phone="+5511955550101")
    linked.add("2", phone="+5511955550102")
    linked.broken = {"1"}
    assert notify("1", "2").status_code == 503
    assert len(cards()) == 1
    linked.broken = set()
    assert notify("1", "2").status_code == 200
    assert len(cards()) == 2
    assert linked.reads == ["1", "2", "1"]  # o que já entrou não é buscado de novo


def test_a_large_batch_is_finished_in_resends(linked, notify, cards, monkeypatch):
    monkeypatch.setattr(meta_service, "FETCHED_PER_CALL", 2)
    ids = [linked.add(str(n), phone=f"+55119555501{n:02}") for n in range(1, 4)]
    assert notify(*ids).status_code == 503
    assert notify(*ids).status_code == 200
    assert len(cards()) == 3


def test_simultaneous_notices_do_not_duplicate(linked, notify, cards):
    linked.add()
    with ThreadPoolExecutor(4) as pool:
        assert {r.status_code for r in pool.map(lambda _: notify("1"), range(4))} == {200}
    assert len(cards()) == 1


def test_unreachable_people_are_counted_once(world, funnel, linked, notify, cards):  # noqa: F811
    linked.add(phone="<test lead: dummy data for phone_number>")
    for _ in range(2):
        assert notify("1").status_code == 200
    world.manager.post(f"{funnel.url}/meta/recover").raise_for_status()
    assert (cards(), world.manager.get(f"{funnel.url}/meta").json()["unreadable"]) == ([], 1)


def test_lost_leads_are_recovered_once(world, funnel, linked, notify, cards, monkeypatch):  # noqa: F811
    linked.add("1", phone="+5511955550101")
    notify("1")
    linked.add("2", phone="+5511955550102")
    linked.add("3", phone="+5511955550103")
    linked.add("4", phone="+5511955550104", at=NOW - timedelta(days=8))
    monkeypatch.setattr(meta_service, "RECOVERED_PER_CALL", 1)
    url = f"{funnel.url}/meta/recover"
    assert world.manager.post(url).json() == {"added": 1, "more": True}
    assert world.manager.post(url).json() == {"added": 1, "more": False}
    assert world.manager.post(url).json() == {"added": 0, "more": False}
    assert len(cards()) == 3


def test_unlinking_stops_the_leads_and_frees_the_page(world, funnel, linked, notify, cards):  # noqa: F811
    url = f"{funnel.url}/meta"
    assert link(world, funnel, OTHER).status_code == 409  # antes, desligar a atual
    assert world.manager.delete(url).status_code == 204
    assert linked.subscribed == set()
    linked.add()
    assert notify("1").status_code == 200  # aceito e ignorado: reenviar não adiantaria
    assert cards() == []
    assert world.manager.get(url).json()["state"] == "disconnected"
    assert world.manager.post(f"{url}/recover").status_code == 404
    pele = load(world.manager, f"/organizations/{world.pele.id}")
    assert link(world, pele).status_code == 204
    assert link(world, funnel).status_code == 409


def test_unlinking_works_even_if_the_clinic_already_removed_the_access(world, funnel, linked):  # noqa: F811
    linked.failure = httpx.Response(400, json={"error": {"code": 190}})
    assert world.manager.delete(f"{funnel.url}/meta").status_code == 204


@pytest.mark.parametrize(
    ("failure", "state"),
    [
        (httpx.Response(400, json={"error": {"code": 190}}), "blocked"),
        (httpx.Response(400, json={"error": {"code": 4}}), "unavailable"),
        (httpx.Response(500, json={}), "unavailable"),
        (httpx.Response(200, text="<html>"), "unavailable"),
        (httpx.ConnectError("fora do ar"), "unavailable"),
    ],
)
def test_the_screen_shows_why_leads_stopped(world, funnel, linked, failure, state):  # noqa: F811
    linked.failure = failure
    assert world.manager.get(f"{funnel.url}/meta").json()["state"] == state
    linked.failure = None
    linked.subscribed.clear()  # alguém removeu o aplicativo da página
    assert world.manager.get(f"{funnel.url}/meta").json()["state"] == "blocked"


def test_a_failure_links_nothing(world, funnel, meta):  # noqa: F811
    assert link(world, funnel, "4040").status_code == 400
    assert link(world, funnel, "../me").status_code == 400
    meta.failure = httpx.Response(500, json={})
    assert link(world, funnel).status_code == 503
    meta.failure = None
    assert world.manager.get(f"{funnel.url}/meta").json()["source"] is None


def test_only_staff_controls_the_page(world, funnel, linked):  # noqa: F811
    url = f"{funnel.url}/meta"
    for client in (world.operator, world.client):
        assert client.get(url).status_code == 403
        assert client.get(f"{url}/pages").status_code == 403
        assert client.put(url, json={}).status_code == 403
        assert client.delete(url).status_code == 403
        assert client.post(f"{url}/recover").status_code == 403


def test_without_configuration_the_rest_keeps_working(app, world, funnel):  # noqa: F811
    assert world.manager.get(f"{funnel.url}/meta").json()["state"] == "off"
    assert world.manager.get(f"{funnel.url}/meta/pages").status_code == 503
    assert TestClient(app).post("/meta/events", content=b"{}").status_code == 401
    empty = {"X-Hub-Signature-256": "sha256=" + hmac.new(b"", b"{}", hashlib.sha256).hexdigest()}
    assert TestClient(app).post("/meta/events", content=b"{}", headers=empty).status_code == 401
    assert TestClient(app).get("/meta/events").status_code == 401


def test_no_key_is_stored_and_personal_data_stays_encrypted(linked, notify, db):
    linked.add(pergunta="Resposta sigilosa")
    notify("1")
    as_staff(db)
    stored = "".join(
        str(db.execute(text(f"SELECT * FROM {table}")).all())  # noqa: S608
        for table in ("lead_sources", "audit_logs", "opportunity_events", "contacts")
    )
    assert "José" not in stored and "sigilosa" not in stored
    assert f"page-{PAGE}" not in stored and TOKEN not in stored
    assert uuid.UUID(str(db.scalar(text("SELECT id FROM lead_sources"))))
