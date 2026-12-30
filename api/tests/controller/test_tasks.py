import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import set_actor
from tests.conftest import as_staff
from tests.controller.test_crm import card, funnel, load  # noqa: F401

SOON, LATER = "2027-01-04T18:00:00Z", "2027-01-08T12:00:00Z"


def body(title="Ligar sobre o implante", due_at=SOON, **changes):
    return {"request_id": str(uuid.uuid4()), "title": title, "due_at": due_at} | changes


@pytest.fixture
def opportunity(world, funnel, card):  # noqa: F811
    """Já com o primeiro contato feito, para sobrarem só as tarefas de cada teste."""
    url = f"{funnel.url}/tasks/{card['next_task']['id']}/done"
    world.operator.put(url, json={"done": True}).raise_for_status()
    return f"{funnel.url}/opportunities/{card['id']}"


@pytest.fixture
def task(world, opportunity):
    response = world.operator.post(f"{opportunity}/tasks", json=body())
    assert response.status_code == 201, response.text
    return response.json()


def test_a_new_opportunity_starts_the_clock_and_handing_it_over_does_not_reset_it(world, funnel):  # noqa: F811
    contact = world.manager.post(
        f"{funnel.url}/contacts", json={"name": "Rui", "phone": "11955554444"}
    ).json()
    created = world.manager.post(
        f"{funnel.url}/opportunities",
        json={
            "request_id": str(uuid.uuid4()),
            "contact_id": contact["id"],
            "pipeline_id": funnel.id,
            "title": "Clareamento",
        },
    ).json()
    task = created["next_task"]
    assert (task["title"], task["sla_minutes"]) == ("Fazer o primeiro contato", 20)
    start = datetime.fromisoformat(created["created_at"])
    assert datetime.fromisoformat(task["due_at"]) - start == timedelta(minutes=20)

    opportunity = f"{funnel.url}/opportunities/{created['id']}"
    me = world.operator.get("/auth/me").json()["id"]
    world.manager.put(f"{opportunity}/owner", json={"owner_id": me}).raise_for_status()
    [mine] = world.operator.get(f"{funnel.url}/tasks?owner_id={me}").json()
    assert (mine["id"], mine["due_at"]) == (task["id"], task["due_at"])

    done = world.operator.put(f"{funnel.url}/tasks/{task['id']}/done", json={"done": True})
    assert done.status_code == 200
    assert world.operator.get(opportunity).json()["opportunity"]["next_task"] is None


def test_next_action_is_the_pending_task_due_first(world, funnel, opportunity):  # noqa: F811
    world.operator.post(f"{opportunity}/tasks", json=body("Depois", LATER))
    first = world.operator.post(f"{opportunity}/tasks", json=body("Antes")).json()

    def on_board():
        columns = world.client.get(f"{funnel.url}/pipelines/{funnel.id}/board").json()
        return columns[0]["cards"][0]["next_task"]

    assert on_board()["title"] == "Antes"
    done = world.operator.put(f"{funnel.url}/tasks/{first['id']}/done", json={"done": True})
    assert done.json()["done_at"]
    assert on_board()["title"] == "Depois"
    detail = world.operator.get(opportunity).json()
    assert [t["title"] for t in detail["tasks"]] == ["Depois"]
    latest = detail["history"][0]
    assert (latest["kind"], latest["note"], latest["actor_name"]) == (
        "task_done",
        "Antes",
        "operador",
    )


def test_pending_list_by_due_date_and_owner(world, funnel, opportunity):  # noqa: F811
    for title, due in (("Depois", LATER), ("Antes", SOON)):
        world.operator.post(f"{opportunity}/tasks", json=body(title, due))
    url = f"{funnel.url}/tasks"
    found = world.operator.get(url).json()
    assert [t["title"] for t in found] == ["Antes", "Depois"]
    assert (found[0]["contact_name"], found[0]["owner_name"]) == ("Marina", "operador")
    page = world.operator.get(f"{url}?limit=1&after={found[0]['id']}").json()
    assert [t["title"] for t in page] == ["Depois"]
    me = world.operator.get("/auth/me").json()["id"]
    colleague = world.both_operator.get("/auth/me").json()["id"]
    assert len(world.operator.get(f"{url}?owner_id={me}").json()) == 2
    assert world.operator.get(f"{url}?owner_id={colleague}").json() == []


def test_lost_opportunity_hides_its_tasks_until_reopened(world, funnel, opportunity, task):  # noqa: F811
    world.operator.post(
        f"{opportunity}/lose", json={"loss_reason_id": funnel.reasons[0]["id"]}
    ).raise_for_status()
    assert world.operator.get(f"{funnel.url}/tasks").json() == []
    assert world.operator.post(f"{opportunity}/tasks", json=body()).status_code == 409
    done = world.operator.put(f"{funnel.url}/tasks/{task['id']}/done", json={"done": True})
    assert done.status_code == 409
    world.operator.post(f"{opportunity}/reopen")
    assert len(world.operator.get(f"{funnel.url}/tasks").json()) == 1


def test_tasks_follow_the_permissions_of_the_opportunity(world, funnel, opportunity, task):  # noqa: F811
    url = f"{funnel.url}/tasks/{task['id']}"
    change = {"title": "x", "due_at": LATER}
    for user in (world.both_operator, world.client):
        assert len(user.get(f"{funnel.url}/tasks").json()) == 1
        assert user.post(f"{opportunity}/tasks", json=body()).status_code == 403
        assert user.post(f"{opportunity}/notes", json={"text": "x"}).status_code == 403
        assert user.put(url, json=change).status_code == 403
        assert user.put(f"{url}/done", json={"done": True}).status_code == 403
    # Sem responsável, quem mexe na tarefa assume a oportunidade.
    world.operator.put(f"{opportunity}/owner", json={"owner_id": None})
    assert world.both_operator.put(url, json=change).status_code == 200
    assert world.operator.get(opportunity).json()["opportunity"]["owner_name"] == "ambas"
    assert world.operator.put(url, json=change).status_code == 403


def test_finishing_twice_is_recorded_once_and_can_be_undone(world, funnel, opportunity, task):  # noqa: F811
    url = f"{funnel.url}/tasks/{task['id']}"
    with ThreadPoolExecutor(4) as pool:
        results = pool.map(
            lambda who: who.put(f"{url}/done", json={"done": True}).status_code,
            [world.operator, world.manager, world.superadmin, world.manager],
        )
    assert list(results) == [200] * 4
    history = world.operator.get(opportunity).json()["history"]
    done = [e for e in history if (e["kind"], e["note"]) == ("task_done", task["title"])]
    assert len(done) == 1
    assert world.operator.put(url, json={"title": "x", "due_at": LATER}).status_code == 409
    undone = world.operator.put(f"{url}/done", json={"done": False}).json()
    assert undone["done_at"] is None


def test_repeated_submission_does_not_duplicate(world, funnel, opportunity):  # noqa: F811
    same = body()
    assert world.operator.post(f"{opportunity}/tasks", json=same).status_code == 201
    assert world.operator.post(f"{opportunity}/tasks", json=same).status_code == 409
    assert len(world.operator.get(f"{funnel.url}/tasks").json()) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"title": " "},
        {"title": "x" * 121},
        {"due_at": "2027-01-04T18:00:00"},  # sem fuso, a hora seria ambígua
        {"due_at": "9999-12-31T23:59:59-03:00"},
        {"due_at": "0202-01-04T18:00:00Z"},
        {"done": True},
    ],
)
def test_invalid_tasks_are_refused(world, opportunity, change):
    assert world.operator.post(f"{opportunity}/tasks", json=body(**change)).status_code == 400


def test_notes_go_to_the_history(world, opportunity):
    written = "Pediu retorno.\r\n\r\nPrefere à tarde."
    assert world.operator.post(f"{opportunity}/notes", json={"text": written}).status_code == 201
    event = world.client.get(opportunity).json()["history"][0]
    assert (event["kind"], event["note"]) == ("note", "Pediu retorno.\n\nPrefere à tarde.")
    for refused in (" \n ", "x" * 2001, "a\x00b"):
        response = world.operator.post(f"{opportunity}/notes", json={"text": refused})
        assert response.status_code == 400


def test_tasks_do_not_cross_organizations(world, funnel, opportunity, task, db):  # noqa: F811
    other = load(world.manager, f"/organizations/{world.pele.id}")
    crossed = f"{other.url}/tasks/{task['id']}"
    both = world.both_operator
    assert both.get(f"{other.url}/tasks").json() == []
    assert both.put(f"{crossed}/done", json={"done": True}).status_code == 404
    assert both.put(crossed, json={"title": "x", "due_at": LATER}).status_code == 404
    assert both.get(f"{other.url}/tasks?after={task['id']}").status_code == 404
    path = opportunity.replace(str(world.sorriso.id), str(world.pele.id))
    assert both.post(f"{path}/tasks", json=body()).status_code == 404
    assert both.post(f"{path}/notes", json={"text": "x"}).status_code == 404
    # Mesmo que a API falhasse, o banco recusa a mistura.
    as_staff(db)
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE tasks SET organization_id = :o"), {"o": world.pele.id})


def test_tasks_and_notes_are_encrypted_and_isolated_by_the_database(
    world,
    opportunity,
    task,
    db,
):
    world.operator.post(f"{opportunity}/notes", json={"text": "Tem medo de anestesia"})
    set_actor(db, uuid.uuid4(), all_organizations=False)  # alguém sem nenhuma clínica
    assert db.execute(text("SELECT * FROM tasks")).all() == []
    as_staff(db)
    stored = str(db.execute(text("SELECT * FROM tasks")).all())
    stored += str(db.execute(text("SELECT * FROM opportunity_events")).all())
    assert "implante" not in stored and "anestesia" not in stored
    with pytest.raises(Exception, match="permission denied"):
        db.execute(text("DELETE FROM tasks"))
