import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.config import Settings
from app.controller.deps import whatsapp_gateway
from app.database import get_session_factory, set_actor
from app.gateway.evolution import Evolution
from app.model import User
from app.service import whatsapp_service
from tests.conftest import as_staff
from tests.controller.test_crm import funnel  # noqa: F401

KEY = "k" * 32
PNG = "data:image/png;base64,AAAA"


class FakeEvolution:
    """Responde como a Evolution 2.4.0 e guarda o que recebeu."""

    def __init__(self):
        self.state: str | None = None
        self.calls: list[tuple[str, str]] = []
        self.created: dict = {}
        self.sent: list[dict] = []
        self.failure: httpx.Response | Exception | None = None
        self.on_send = lambda: None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        assert request.headers["apikey"] == KEY
        if isinstance(self.failure, Exception):
            raise self.failure
        if self.failure:
            return self.failure
        if path == "/instance/create":
            self.created, self.state = json.loads(request.content), "close"
            return httpx.Response(201, json={})
        if path == "/instance/fetchInstances":
            return httpx.Response(200, json=[{"ownerJid": "5511900000000@s.whatsapp.net"}])
        if self.state is None:
            return httpx.Response(404, json={})
        if path.startswith("/instance/connectionState"):
            return httpx.Response(200, json={"instance": {"state": self.state}})
        if path.startswith("/instance/connect/"):
            self.state = "connecting"
            return httpx.Response(200, json={"base64": PNG, "code": "segredo"})
        if path.startswith("/instance/delete/"):
            self.state = None
            return httpx.Response(200, json={})
        self.sent.append(json.loads(request.content))
        self.on_send()
        return httpx.Response(201, json={})


@pytest.fixture
def evolution(app):
    fake = FakeEvolution()
    settings = Settings(evolution_url="http://evolution", evolution_key=KEY)
    gateway = Evolution(settings, httpx.MockTransport(fake))
    app.dependency_overrides[whatsapp_gateway] = lambda: gateway
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def connected(world, funnel, evolution):  # noqa: F811
    response = world.manager.put(f"{funnel.url}/whatsapp", json={"pipeline_id": funnel.id})
    assert response.status_code == 204, response.text
    evolution.state = "open"
    return evolution


@pytest.fixture
def event(app, connected):
    external = TestClient(app)
    header = connected.created["webhook"]["headers"]

    def do(name, data, headers=header):
        return external.post(
            "/whatsapp/events", json={"event": name, "data": data}, headers=headers
        )

    return do


@pytest.fixture
def write(event):
    """Uma mensagem que chega pelo WhatsApp."""

    def do(body="Quero um orçamento", *, number="5511955550143", id=None, from_me=False, **extra):
        data = {
            "key": {
                "id": id or uuid.uuid4().hex,
                "remoteJid": f"{number}@s.whatsapp.net",
                "fromMe": from_me,
            },
            "pushName": "José Lima",
            "message": {"conversation": body},
            "messageType": "conversation",
            "messageTimestamp": 1_767_000_000,
        }
        response = event("messages.upsert", data | extra)
        assert response.status_code == 200, response.text

    return do


@pytest.fixture
def cards(world, funnel):  # noqa: F811
    return lambda: world.manager.get(f"{funnel.url}/opportunities").json()


@pytest.fixture
def talk(funnel):  # noqa: F811
    def do(client, card, body=None, request_id=None):
        url = f"{funnel.url}/opportunities/{card['id']}/messages"
        if body is None:
            return client.get(url)
        return client.post(url, json={"request_id": request_id or str(uuid.uuid4()), "text": body})

    return do


def test_connection_is_prepared_with_its_own_code(world, funnel, evolution):  # noqa: F811
    url = f"{funnel.url}/whatsapp"
    before = world.manager.get(url).json()
    assert (before["state"], before["source"]) == ("disconnected", None)
    operator = world.manager.get(f"{funnel.url}/operators").json()[0]["id"]
    body = {"pipeline_id": funnel.id, "owner_ids": [operator]}
    assert world.manager.put(url, json=body).status_code == 204
    created = evolution.created
    assert created["groupsIgnore"] and not created["syncFullHistory"]
    assert created["webhook"]["events"] == ["MESSAGES_UPSERT", "MESSAGES_UPDATE"]
    assert world.manager.post(f"{url}/qr").json() == {"state": "waiting", "image": PNG}
    evolution.state = "open"
    assert world.manager.post(f"{url}/qr").json() == {"state": "connected", "image": None}
    status = world.manager.get(url).json()
    assert (status["state"], status["phone"]) == ("connected", "5511900000000")
    assert status["source"]["owner_ids"] == [operator]
    # O número tem a própria tela: não aparece entre as integrações por código.
    assert world.manager.get(f"{funnel.url}/lead-sources").json() == []
    assert world.manager.put(url, json=body).status_code == 409


def test_only_staff_controls_the_number(world, funnel, connected):  # noqa: F811
    url = f"{funnel.url}/whatsapp"
    for client in (world.operator, world.client):
        assert client.get(url).status_code == 403
        assert client.put(url, json={"pipeline_id": funnel.id}).status_code == 403
        assert client.post(f"{url}/qr").status_code == 403
        assert client.delete(url).status_code == 403


def test_disconnecting_ends_the_session_and_keeps_the_conversations(
    world,
    funnel,  # noqa: F811
    connected,
    write,
    event,
    cards,
    talk,
):
    write()
    assert world.manager.delete(f"{funnel.url}/whatsapp").status_code == 204
    assert connected.state is None
    assert event("messages.upsert", {}).status_code == 401  # o código deixou de valer
    conversation = talk(world.operator, cards()[0]).json()
    assert len(conversation["messages"]) == 1
    assert conversation["blocked"] == "O WhatsApp desta clínica não está conectado"
    old = connected.created["webhook"]["headers"]
    body = {"pipeline_id": funnel.id}
    assert world.manager.put(f"{funnel.url}/whatsapp", json=body).status_code == 204
    assert connected.created["webhook"]["headers"] != old
    assert event("messages.upsert", {}).status_code == 401


@pytest.mark.parametrize(
    ("failure", "state"),
    [
        (httpx.Response(503, json={"code": "LICENSE_REQUIRED"}), "unlicensed"),
        (httpx.Response(500), "unavailable"),
        (httpx.ConnectError("fora do ar"), "unavailable"),
    ],
)
def test_a_failure_leaves_nothing_half_done(world, funnel, evolution, failure, state):  # noqa: F811
    evolution.failure = failure
    url = f"{funnel.url}/whatsapp"
    assert world.manager.put(url, json={"pipeline_id": funnel.id}).status_code == 503
    after = world.manager.get(url).json()
    assert (after["state"], after["source"]) == (state, None)


def test_who_answers_sees_if_the_number_is_up(world, funnel, evolution):  # noqa: F811
    url = f"{funnel.url}/whatsapp/state"

    def up():
        response = world.operator.get(url)
        assert response.status_code == 200, response.text
        return response.json()["up"]

    assert up() is None  # nunca conectou
    world.manager.put(f"{funnel.url}/whatsapp", json={"pipeline_id": funnel.id}).raise_for_status()
    assert up() is False  # falta ler o QR code
    evolution.state = "open"
    assert up() is True
    assert world.operator.get(url).json() == {"up": True}  # sem o telefone
    for failure in (
        httpx.Response(503, json={"code": "LICENSE_REQUIRED"}),
        httpx.Response(500),
        httpx.ReadTimeout("lenta"),
    ):
        evolution.failure = failure
        assert up() is False
    evolution.failure = None
    world.manager.delete(f"{funnel.url}/whatsapp").raise_for_status()
    assert up() is None
    assert world.client.get(url).status_code == 403
    assert world.other_client.get(url).status_code == 404


def test_without_configuration_the_rest_keeps_working(world, funnel):  # noqa: F811
    url = f"{funnel.url}/whatsapp"
    assert world.manager.get(url).json()["state"] == "off"
    assert world.manager.put(url, json={"pipeline_id": funnel.id}).status_code == 503


def test_a_first_message_opens_a_card_and_repeating_changes_nothing(world, write, cards, talk):
    for _ in range(2):
        write(id="A1", number="5521988887777")
    write("Alô?", number="552188887777")  # o mesmo celular, sem o nono dígito
    found = cards()
    assert len(found) == 1
    assert (found[0]["contact_name"], found[0]["source"]) == ("José Lima", "WhatsApp")
    assert found[0]["next_task"]["title"] == "Responder no WhatsApp"
    messages = talk(world.operator, found[0]).json()["messages"]
    assert [m["body"] for m in messages] == ["Quero um orçamento", "Alô?"]
    assert {m["direction"] for m in messages} == {"in"}


def test_simultaneous_messages_open_a_single_card(write, cards):
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: write(f"Mensagem {n}"), range(6)))
    assert len(cards()) == 1


def test_after_a_sale_messages_stay_on_the_won_card(world, funnel, write, cards):  # noqa: F811
    write()
    card = cards()[0]
    stages = world.manager.get(f"{funnel.url}/pipelines").json()
    won = next(s for p in stages if p["id"] == card["pipeline_id"] for s in p["stages"] if s["won"])
    move = {"from_stage_id": card["stage_id"], "to_stage_id": won["id"]}
    url = f"{funnel.url}/opportunities/{card['id']}/move"
    assert world.manager.post(url, json=move).status_code == 200
    write("Que horas é a consulta?")
    assert [c["id"] for c in cards()] == [card["id"]]


def test_messages_typed_on_the_phone(world, write, cards, talk):
    write("Oi, fornecedor", from_me=True)
    assert cards() == []  # não vira contato: pode ser uma conversa pessoal
    write()
    write("Custa R$ 900", from_me=True)
    last = talk(world.operator, cards()[0]).json()["messages"][-1]
    assert (last["direction"], last["status"], last["sender_name"]) == ("out", "sent", None)


def test_the_reply_clock_starts_at_the_first_unanswered_message(
    world,
    funnel,  # noqa: F811
    connected,
    write,
    cards,
    talk,
):
    first = int(time.time()) - 300
    write(messageTimestamp=first)
    write("Alô?", messageTimestamp=first + 240)  # insistir não renova o prazo
    task = cards()[0]["next_task"]
    assert (task["title"], task["sla_minutes"]) == ("Responder no WhatsApp", 20)
    assert datetime.fromisoformat(task["due_at"]).timestamp() == first + 20 * 60
    # Uma tarefa ainda mais atrasada não esconde quem espera resposta.
    url = f"{funnel.url}/opportunities/{cards()[0]['id']}/tasks"
    body = {"request_id": str(uuid.uuid4()), "title": "Ligar", "due_at": "2025-01-02T12:00:00Z"}
    assert world.manager.post(url, json=body).status_code == 201
    assert cards()[0]["next_task"]["id"] == task["id"]

    # Se o envio falha, a pessoa continua esperando, com o mesmo prazo.
    connected.failure = httpx.Response(500)
    assert talk(world.operator, cards()[0], "Olá!").status_code == 503
    assert cards()[0]["next_task"] == task
    connected.failure = None
    assert talk(world.operator, cards()[0], "Olá!").status_code == 201
    after = cards()[0]["next_task"]
    assert (after["title"], after["sla_minutes"]) == ("Ligar", None)


def test_answering_on_the_phone_stops_the_clock(world, funnel, write, cards):  # noqa: F811
    write()
    write("Custa R$ 900", from_me=True)
    [card] = cards()
    assert card["next_task"] is None
    detail = world.operator.get(f"{funnel.url}/opportunities/{card['id']}").json()
    done = detail["history"][0]
    assert (done["kind"], done["actor_name"]) == ("task_done", None)


def test_a_postponed_reply_does_not_hide_a_new_message(world, funnel, write, cards):  # noqa: F811
    write()
    task = cards()[0]["next_task"]
    later = {"title": task["title"], "due_at": "2099-01-02T12:00:00Z"}
    url = f"{funnel.url}/tasks/{task['id']}"
    assert world.manager.put(url, json=later).status_code == 200
    write("Mudei de ideia, quero hoje")
    assert cards()[0]["next_task"]["id"] != task["id"]


def test_unidentified_numbers_are_counted(world, funnel, write, cards):  # noqa: F811
    write(number="13055551234")
    assert cards() == []
    assert world.manager.get(f"{funnel.url}/whatsapp").json()["unidentified"] == 1


def test_sending_and_following_the_delivery(world, connected, write, event, cards, talk):
    write()
    write("Alô?")
    card = cards()[0]
    response = talk(world.operator, card, "Olá!\nPosso ajudar?")
    assert response.status_code == 201, response.text
    assert (response.json()["status"], response.json()["sender_name"]) == ("sent", "operador")
    sent = connected.sent[0]
    assert (sent["number"], sent["text"]) == ("5511955550143", "Olá!\nPosso ajudar?")
    assert sent["linkPreview"] is False
    # A própria mensagem volta como aviso e não aparece duas vezes.
    write("Olá!", id=sent["messageId"], from_me=True)
    for status in ("READ", "DELIVERY_ACK"):
        update = {"keyId": sent["messageId"], "fromMe": True, "status": status}
        assert event("messages.update", update).status_code == 200
    messages = talk(world.operator, card).json()["messages"]
    assert [m["status"] for m in messages] == [None, None, "read"]
    # Responder assume o card e conclui o aviso.
    after = cards()[0]
    assert (after["owner_name"], after["next_task"]) == ("operador", None)


def test_a_known_lead_who_writes_keeps_the_same_card(
    app,
    world,
    funnel,  # noqa: F811
    connected,
    write,
    cards,
    talk,
):
    body = {"name": "Site", "pipeline_id": funnel.id}
    token = world.manager.post(f"{funnel.url}/lead-sources", json=body).json()["token"]
    lead = {"name": "Lia Prado", "phone": "11955550143"}
    for _ in range(2):  # o segundo deixa o aviso "Retornar"
        header = {"Authorization": f"Bearer {token}"}
        TestClient(app).post("/leads", json=lead, headers=header).raise_for_status()
    detail = f"{funnel.url}/opportunities/{cards()[0]['id']}"
    assert world.operator.get(detail).json()["has_messages"] is False
    write()
    assert [c["contact_name"] for c in cards()] == ["Lia Prado"]
    assert world.operator.get(detail).json()["has_messages"] is True
    assert talk(world.operator, cards()[0], "Oi, Lia!").status_code == 201
    assert cards()[0]["next_task"] is None


def test_the_same_request_is_sent_once(world, connected, write, cards, talk):
    write()
    request_id = str(uuid.uuid4())
    codes = [talk(world.operator, cards()[0], "Oi", request_id).status_code for _ in range(2)]
    assert codes == [201, 409]
    assert len(connected.sent) == 1


@pytest.mark.parametrize(
    ("failure", "code", "status"),
    [
        (httpx.ReadTimeout("sem resposta"), 201, "sending"),
        (httpx.ConnectError("fora do ar"), 503, "failed"),
        (httpx.Response(500), 503, "failed"),
        (httpx.Response(400, json={"message": [{"exists": False}]}), 400, "failed"),
    ],
)
def test_a_failed_message_is_never_shown_as_sent(
    world, connected, write, cards, talk, failure, code, status
):
    write()
    connected.failure = failure
    assert talk(world.operator, cards()[0], "Oi").status_code == code
    assert talk(world.operator, cards()[0]).json()["messages"][-1]["status"] == status


def test_refusing_contact_blocks_sending(world, funnel, connected, write, cards, talk):  # noqa: F811
    write()
    card = cards()[0]
    url = f"{funnel.url}/contacts/{card['contact_id']}/consent"
    world.operator.put(url, json={"consent": "refused"}).raise_for_status()
    response = talk(world.manager, card, "Promoção!")
    assert response.status_code == 403
    write("Oi de novo")  # o que a pessoa escreve continua chegando
    assert talk(world.manager, card).json()["blocked"] == "Esta pessoa pediu para não ser contatada"
    assert connected.sent == []


def test_starting_a_conversation_requires_authorization(world, funnel, connected, talk):  # noqa: F811
    card = world.manager.post(f"{funnel.url}/opportunities", json=funnel.body()).json()
    assert talk(world.manager, card, "Oi").status_code == 403
    url = f"{funnel.url}/contacts/{card['contact_id']}/consent"
    world.manager.put(url, json={"consent": "granted"}).raise_for_status()
    opportunity = f"{funnel.url}/opportunities/{card['id']}"

    def waiting():
        return world.manager.get(opportunity).json()["opportunity"]["next_task"]

    assert waiting()["title"] == "Fazer o primeiro contato"
    assert talk(world.manager, card, "Oi").status_code == 201
    assert waiting() is None


def test_who_reads_and_writes(world, connected, write, cards, talk):
    write()
    card = cards()[0]
    assert talk(world.client, card).status_code == 403
    assert talk(world.other_client, card).status_code == 404
    assert talk(world.operator, card, "Oi").status_code == 201
    assert talk(world.both_operator, card, "Oi").status_code == 403  # já é de outro operador
    assert talk(world.both_operator, card).status_code == 200


def test_sending_is_limited_per_minute(world, connected, write, cards, talk, monkeypatch):
    monkeypatch.setattr(whatsapp_service, "SENT_PER_MINUTE", 2)
    write()
    codes = [talk(world.operator, cards()[0], "Oi").status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_codes_are_not_interchangeable(app, world, funnel, event):  # noqa: F811
    body = {"name": "Site", "pipeline_id": funnel.id}
    form = world.manager.post(f"{funnel.url}/lead-sources", json=body).json()["token"]
    assert event("x", {}, {"Authorization": f"Bearer {form}"}).status_code == 401
    assert event("x", {}, {}).status_code == 401
    assert event("x", {}).status_code == 200


def test_the_number_is_not_managed_as_a_form(world, funnel, connected):  # noqa: F811
    source = world.manager.get(f"{funnel.url}/whatsapp").json()["source"]["id"]
    url = f"{funnel.url}/lead-sources/{source}"
    assert world.manager.post(f"{url}/token").status_code == 404
    assert world.manager.put(f"{url}/active", json={"active": False}).status_code == 404
    assert world.manager.put(f"{url}/owners", json={"owner_ids": []}).status_code == 200


def test_one_clinic_never_reaches_the_messages_of_another(world, write, cards):
    write()
    card = cards()[0]
    url = f"/organizations/{world.pele.id}/opportunities/{card['id']}/messages"
    assert world.manager.get(url).status_code == 404
    with get_session_factory()() as db:  # consultas sem filtro nenhum, direto no banco
        count = text("SELECT count(*) FROM messages")
        assert db.scalar(count) == 0
        for email, visible in (("outro@exemplo.com", 0), ("operador@exemplo.com", 1)):
            user = db.scalar(select(User.id).where(User.email == email))
            set_actor(db, user, all_organizations=False)
            assert db.scalar(count) == visible


def test_conversations_are_encrypted_and_cannot_be_rewritten(write, db, owner_engine):
    write("Tenho diabetes")
    with owner_engine.connect() as connection:
        stored = str(connection.execute(text("SELECT * FROM messages")).all())
        logged = str(connection.execute(text("SELECT * FROM audit_logs")).all())
    assert "diabetes" not in stored + logged
    for change in ("UPDATE messages SET body = 'x'", "DELETE FROM messages"):
        as_staff(db)
        with pytest.raises(ProgrammingError):
            db.execute(text(change))
        db.rollback()


def test_reading_is_audited_once_while_the_screen_refreshes(
    world, write, cards, talk, owner_engine
):
    write()
    for _ in range(3):
        talk(world.operator, cards()[0])
    with owner_engine.connect() as connection:
        query = "SELECT count(*) FROM audit_logs WHERE action = 'conversation.viewed'"
        assert connection.scalar(text(query)) == 1
