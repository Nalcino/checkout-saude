import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import set_integration
from app.security import digest
from app.service import intake_service
from tests.conftest import as_staff
from tests.controller.test_crm import funnel  # noqa: F401


def row(name="José Lima", phone="11955550143", **changes):
    return {"name": name, "phone": phone} | changes


@pytest.fixture
def send(world, funnel):  # noqa: F811
    def do(*rows, client=world.manager, **changes):
        body = {"pipeline_id": funnel.id, "source": "Base antiga", "rows": list(rows)}
        return client.post(f"{funnel.url}/imports", json=body | changes)

    return do


@pytest.fixture
def cards(world, funnel):  # noqa: F811
    return lambda: world.manager.get(f"{funnel.url}/opportunities").json()


@pytest.fixture
def source(world, funnel):  # noqa: F811
    body = {"name": "Site", "pipeline_id": funnel.id}
    response = world.manager.post(f"{funnel.url}/lead-sources", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def lead(app, source):
    """Um sistema externo: sem cookie e sem o cabeçalho da tela."""
    external = TestClient(app)

    def do(token=source["token"], **body):
        headers = {"Authorization": f"Bearer {token}"}
        return external.post("/leads", json=row() | body, headers=headers)

    return do


def outcomes(response):
    assert response.status_code == 200, response.text
    return [r["outcome"] for r in response.json()]


def contact_of(world, funnel, phone="11955550143"):  # noqa: F811
    return world.manager.post(f"{funnel.url}/contacts/search", json={"phone": phone}).json()[0]


def test_import_reports_each_row_and_can_be_repeated(world, send, cards):
    rows = [
        row(title="Implante", value_cents=480_000, consent="granted"),
        row("Marina", "(11) 95555-0142"),  # contato que já existia
        row("Sem contato", None),
        row("Repetido", "11 95555-0143"),
        row("Fone ruim", "123"),
        {"name": "X", "phone": "11955550199", "cpf": "1"},
    ]
    first = send(*rows)
    assert outcomes(first) == ["created", "linked", "error", "skipped", "error", "error"]
    messages = [r["message"] for r in first.json() if r["message"]]
    assert messages[:2] == ["Informe telefone ou e-mail", "Telefone: deve ter DDD e número"]
    assert outcomes(send(*rows)) == ["skipped", "skipped", "error", "skipped", "error", "error"]
    found = {c["contact_name"]: c for c in cards()}
    assert set(found) == {"José Lima", "Marina"}
    assert found["José Lima"]["value_cents"] == 480_000
    assert found["José Lima"]["owner_id"] is None
    assert found["Marina"]["source"] == "Base antiga"
    # Uma planilha não estoura centenas de prazos de uma vez.
    assert not any(c["next_task"] for c in found.values())


def test_simultaneous_imports_do_not_duplicate(world, send, cards):
    rows = [row(f"Pessoa {n}", f"119555502{n:02}") for n in range(20)]
    with ThreadPoolExecutor(4) as pool:
        clients = [world.manager, world.superadmin] * 2
        results = [outcomes(r) for r in pool.map(lambda c: send(*rows, client=c), clients)]
    assert sum(r.count("created") for r in results) == 20
    assert sum(r.count("error") for r in results) == 0
    assert len(cards()) == 20


@pytest.fixture
def operators(world, funnel):  # noqa: F811
    found = world.manager.get(f"{funnel.url}/operators").json()
    return {o["name"]: o["id"] for o in found}


def test_import_is_divided_in_turns_and_skips_do_not_count(world, funnel, send, cards, operators):  # noqa: F811
    turns = [operators["operador"], operators["ambas"]]
    send(row("Já no funil", "11955550200"))
    rows = [
        row("A", "11955550201"),
        row("Já no funil", "11955550200"),
        row("Ruim", "1"),
        row("B", "11955550202"),
        row("C", "11955550203"),
    ]
    assert outcomes(send(*rows, owner_ids=turns)) == [
        "created",
        "skipped",
        "error",
        "created",
        "created",
    ]
    owners = {c["contact_name"]: c["owner_name"] for c in cards()}
    assert owners == {"Já no funil": None, "A": "operador", "B": "ambas", "C": "operador"}
    [first] = [c for c in cards() if c["contact_name"] == "A"]
    history = world.manager.get(f"{funnel.url}/opportunities/{first['id']}").json()["history"]
    assert [(e["kind"], e["note"], e["actor_name"]) for e in history] == [
        ("owner_changed", "De ninguém para operador", "gestora"),
        ("created", None, "gestora"),
    ]


def test_leads_only_go_to_active_operators_of_the_organization(
    world,
    funnel,  # noqa: F811
    send,
    source,
    operators,
):
    body = {"name": "De fora", "email": "fora@exemplo.com", "role": "operator"}
    created = world.manager.post("/users", json=body | {"organization_ids": [str(world.pele.id)]})
    outsider = created.json()["user"]["id"]
    client = world.client.get("/auth/me").json()["id"]
    manager = world.manager.get("/auth/me").json()["id"]
    url = f"{funnel.url}/lead-sources"
    mine = operators["operador"]
    for ids in ([outsider], [client], [mine, manager], [mine, mine]):
        assert send(row(), owner_ids=ids).status_code == 400
        assert (
            world.manager.put(
                f"{url}/{source['source']['id']}/owners", json={"owner_ids": ids}
            ).status_code
            == 400
        )
        body = {"name": "Outra", "pipeline_id": funnel.id, "owner_ids": ids}
        assert world.manager.post(url, json=body).status_code == 400
    for user in (world.operator, world.client):
        changed = user.put(f"{url}/{source['source']['id']}/owners", json={"owner_ids": []})
        assert changed.status_code == 403


def test_integration_takes_turns_and_ignores_who_left(
    world,
    funnel,  # noqa: F811
    source,
    lead,
    cards,
    operators,
):
    url = f"{funnel.url}/lead-sources/{source['source']['id']}/owners"

    def turns(*names):
        body = {"owner_ids": [operators[n] for n in names]}
        response = world.manager.put(url, json=body)
        assert response.status_code == 200, response.text
        return response.json()["owner_ids"]

    def receive(start, count):
        phones = [f"119555504{n:02}" for n in range(start, start + count)]
        for phone in phones:
            assert lead(name=phone, phone=phone).status_code == 202
        owners = {c["contact_name"]: c["owner_name"] for c in cards()}
        return [owners[phone] for phone in phones]

    turns("operador", "ambas")
    assert receive(0, 4) == ["ambas", "operador"] * 2
    receive(4, 1)  # ambas
    turns("operador", "ambas")  # salvar de novo não reinicia a fila
    assert receive(5, 1) == ["operador"]

    users = f"/users/{operators['ambas']}"
    world.manager.put(f"{users}/active", json={"active": False}).raise_for_status()
    assert receive(6, 2) == ["operador"] * 2
    world.manager.put(f"{users}/active", json={"active": True}).raise_for_status()
    assert receive(8, 1) == ["ambas"]
    only_pele = {"organization_ids": [str(world.pele.id)]}
    world.manager.put(f"{users}/organizations", json=only_pele).raise_for_status()
    assert receive(9, 2) == ["operador"] * 2
    assert turns() == []
    assert receive(11, 1) == [None]


def test_simultaneous_leads_are_divided_equally(
    world,
    funnel,  # noqa: F811
    source,
    lead,
    cards,
    operators,
):
    url = f"{funnel.url}/lead-sources/{source['source']['id']}/owners"
    world.manager.put(url, json={"owner_ids": [*operators.values()]}).raise_for_status()
    with ThreadPoolExecutor(5) as pool:
        results = pool.map(lambda n: lead(phone=f"119555505{n:02}").status_code, range(12))
    assert list(results) == [202] * 12
    owners = [c["owner_name"] for c in cards()]
    assert (owners.count("operador"), owners.count("ambas")) == (6, 6)


def test_only_staff_imports_and_manages_sources(world, funnel, send, source):  # noqa: F811
    url = f"{funnel.url}/lead-sources"
    for user in (world.operator, world.client):
        assert send(row(), client=user).status_code == 403
        assert user.get(url).status_code == 403
        assert user.post(url, json={"name": "x", "pipeline_id": funnel.id}).status_code == 403
        assert user.post(f"{url}/{source['source']['id']}/token").status_code == 403


def test_import_limits(world, funnel, send):  # noqa: F811
    assert send(*[row()] * 101).status_code == 400
    assert send().status_code == 400
    assert send(row(), pipeline_id=str(uuid.uuid4())).status_code == 400
    world.manager.put(f"{funnel.url}/active", json={"active": False})
    assert send(row()).status_code == 409


def test_a_refusal_is_only_undone_by_a_person(world, funnel, send, lead):  # noqa: F811
    send(row(consent="granted"))
    contact = contact_of(world, funnel)
    assert (contact["consent"], contact["consent_origin"]) == ("granted", "Base antiga")
    assert lead(consent=False).status_code == 202
    assert contact_of(world, funnel)["consent"] == "refused"
    send(row(consent="granted"))
    lead(consent=True)
    refused = contact_of(world, funnel)
    assert (refused["consent"], refused["consent_origin"]) == ("refused", "Site")

    url = f"{funnel.url}/contacts/{contact['id']}/consent"
    assert world.client.put(url, json={"consent": "granted"}).status_code == 403
    changed = world.operator.put(url, json={"consent": "granted"}).json()
    assert (changed["consent"], changed["consent_origin"]) == ("granted", "Registrado na tela")
    assert world.operator.put(url, json={"consent": "unknown"}).json()["consent_at"] is None


def test_lead_enters_the_board_without_owner(world, funnel, lead, cards):  # noqa: F811
    response = lead(title="Clareamento", message="Prefiro à tarde", utm_source="anuncio")
    assert (response.status_code, response.json()) == (202, {"status": "recebido"})
    [created] = cards()
    assert (created["title"], created["source"], created["owner_id"]) == (
        "Clareamento",
        "Site",
        None,
    )
    task = created["next_task"]
    assert (task["title"], task["sla_minutes"]) == ("Fazer o primeiro contato", 20)
    detail = world.client.get(f"{funnel.url}/opportunities/{created['id']}").json()
    event = detail["history"][0]
    assert (event["kind"], event["note"], event["actor_name"]) == (
        "created",
        "Prefiro à tarde",
        None,
    )
    [listed] = world.manager.get(f"{funnel.url}/lead-sources").json()
    assert listed["last_received_at"] and "token" not in listed


def test_returning_lead_becomes_a_task_and_retries_are_ignored(world, funnel, lead, cards):  # noqa: F811
    lead(external_id="1")
    [first] = cards()
    for _ in range(2):
        assert lead(external_id="2", message="Ainda quero").status_code == 202
    # Insistir antes do primeiro contato não renova o prazo.
    assert cards()[0]["next_task"] == first["next_task"]
    done = f"{funnel.url}/tasks/{first['next_task']['id']}/done"
    world.manager.put(done, json={"done": True}).raise_for_status()
    lead(external_id="3")
    lead(external_id="1")
    [only] = cards()
    assert only["next_task"]["title"] == "Retornar: novo contato por Site"
    detail = world.operator.get(f"{funnel.url}/opportunities/{only['id']}").json()
    assert [e["kind"] for e in detail["history"]] == [
        "lead_returned",
        "task_done",
        "lead_returned",
        "created",
    ]
    assert len(detail["tasks"]) == 1


def test_simultaneous_leads_do_not_duplicate(lead, cards):
    with ThreadPoolExecutor(5) as pool:
        results = pool.map(lambda n: lead(external_id=str(n)).status_code, range(10))
    assert list(results) == [202] * 10
    assert len(cards()) == 1


def test_invalid_tokens_are_refused_alike(app, world, funnel, source, lead):  # noqa: F811
    url = f"{funnel.url}/lead-sources/{source['source']['id']}"
    answers = [TestClient(app).post("/leads", json=row()), lead(token="errado")]
    renewed = world.manager.post(f"{url}/token").json()["token"]
    answers.append(lead())
    assert lead(token=renewed).status_code == 202
    world.manager.put(f"{url}/active", json={"active": False})
    answers.append(lead(token=renewed))
    world.manager.put(f"{url}/active", json={"active": True})
    assert lead(token=renewed).status_code == 202
    world.manager.put(f"{funnel.url}/active", json={"active": False})
    answers.append(lead(token=renewed))
    assert {(a.status_code, a.text) for a in answers} == {(401, answers[0].text)}


def test_the_token_opens_nothing_else(app, funnel, source):  # noqa: F811
    headers = {"Authorization": f"Bearer {source['token']}", "X-Requested-With": "checkout"}
    external = TestClient(app, headers=headers)
    assert external.get("/organizations").status_code == 401
    assert external.get(f"{funnel.url}/contacts").status_code == 401


def test_session_does_not_replace_the_token(world):
    assert world.superadmin.post("/leads", json=row()).status_code == 401


def test_flood_is_contained(lead, cards, monkeypatch):
    monkeypatch.setattr(intake_service, "LEADS_PER_MINUTE", 3)
    codes = [lead(phone=f"1195555030{n}").status_code for n in range(5)]
    assert codes == [202, 202, 202, 429, 429]
    assert len(cards()) == 3


@pytest.mark.parametrize("change", [{"name": " "}, {"phone": "123"}, {"phone": None}])
def test_invalid_lead_says_why_without_repeating_data(lead, change):
    response = lead(**change)
    assert response.status_code == 400
    assert "123" not in response.text and "José" not in response.text


def test_pipeline_with_an_active_source_stays_active(world, funnel, source):  # noqa: F811
    stages = [{"id": s["id"], "name": s["name"], "won": s["won"]} for s in funnel.stages]
    body = {"name": funnel.name, "active": False, "stages": stages}
    url = f"{funnel.url}/pipelines/{funnel.id}"
    assert world.manager.put(url, json=body).status_code == 409
    source_url = f"{funnel.url}/lead-sources/{source['source']['id']}/active"
    world.manager.put(source_url, json={"active": False})
    assert world.manager.put(url, json=body).status_code == 200
    assert world.manager.put(source_url, json={"active": True}).status_code == 400


def test_the_database_limits_the_token_to_its_organization(world, funnel, source, lead, db):  # noqa: F811
    lead(title="Implante sigiloso")
    pele = f"/organizations/{world.pele.id}"
    other = world.manager.get(f"{pele}/pipelines").json()[0]["id"]
    world.manager.post(f"{pele}/lead-sources", json={"name": "Site", "pipeline_id": other})
    crossed = {"name": "Outra", "pipeline_id": funnel.id}
    assert world.manager.post(f"{pele}/lead-sources", json=crossed).status_code == 400

    def visible(table):
        return db.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: S608

    token_hash = digest(source["token"])
    set_integration(db, token_hash)
    assert (visible("lead_sources"), visible("organizations"), visible("contacts")) == (1, 0, 0)
    set_integration(db, token_hash, world.sorriso.id)
    assert (visible("lead_sources"), visible("organizations")) == (1, 1)
    set_integration(db, digest("errado"))
    assert (visible("lead_sources"), visible("organizations")) == (0, 0)
    as_staff(db)
    assert visible("lead_sources") == 2
    stored = str(db.execute(text("SELECT * FROM lead_sources")).all())
    stored += str(db.execute(text("SELECT * FROM opportunities")).all())
    stored += str(db.execute(text("SELECT * FROM audit_logs")).all())
    assert source["token"] not in stored and "sigiloso" not in stored and "José" not in stored
