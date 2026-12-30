import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.conftest import as_staff


@dataclass
class Funnel:
    url: str
    id: str
    name: str
    stages: list[dict]
    contact_id: str
    reasons: list[dict]

    def body(self, **changes):
        return {
            "request_id": str(uuid.uuid4()),
            "contact_id": self.contact_id,
            "pipeline_id": self.id,
            "title": "Implante",
            "value_cents": 480_000,
        } | changes

    def move(self, client, card, target: int, origin: int = 0):
        body = {
            "from_stage_id": self.stages[origin]["id"],
            "to_stage_id": self.stages[target]["id"],
        }
        return client.post(f"{self.url}/opportunities/{card['id']}/move", json=body)


def load(client, url) -> Funnel:
    pipeline = client.get(f"{url}/pipelines").json()[0]
    contact = client.post(f"{url}/contacts", json={"name": "Marina", "phone": "11955550142"})
    reasons = client.get(f"{url}/loss-reasons").json()
    return Funnel(
        url, pipeline["id"], pipeline["name"], pipeline["stages"], contact.json()["id"], reasons
    )


@pytest.fixture
def funnel(world):
    return load(world.manager, f"/organizations/{world.sorriso.id}")


@pytest.fixture
def card(world, funnel):
    """Oportunidade do operador da Sorriso."""
    response = world.operator.post(f"{funnel.url}/opportunities", json=funnel.body())
    assert response.status_code == 201, response.text
    return response.json()


def test_new_organization_starts_with_editable_pipelines(world):
    created = world.manager.post("/organizations", json={"name": "Visão"}).json()
    pipelines = world.manager.get(f"/organizations/{created['id']}/pipelines").json()
    assert [p["name"] for p in pipelines] == [
        "Novos leads",
        "Propostas e tratamentos",
        "Reativação",
    ]
    assert all(
        [s["won"] for s in p["stages"]].index(True) == len(p["stages"]) - 1 for p in pipelines
    )


def test_card_walks_the_board_until_it_is_won(world, funnel, card):
    assert card["owner_name"] == "operador"
    assert card["stage_id"] == funnel.stages[0]["id"]
    assert funnel.move(world.operator, card, 1).json()["status"] == "open"
    won = funnel.move(world.operator, card, -1, origin=1).json()
    assert won["status"] == "won" and won["closed_at"]

    board = world.client.get(f"{funnel.url}/pipelines/{funnel.id}/board").json()
    assert [c["count"] for c in board] == [0] * (len(board) - 1) + [1]
    assert board[-1]["value_cents"] == 480_000
    assert board[-1]["cards"][0]["contact_name"] == "Marina"

    detail = world.client.get(f"{funnel.url}/opportunities/{card['id']}").json()
    assert [e["kind"] for e in detail["history"]] == ["won", "moved", "created"]
    assert detail["history"][0]["from_stage"] == funnel.stages[1]["name"]


def test_losing_keeps_the_stage_and_reopening_restores_it(world, funnel, card):
    url = f"{funnel.url}/opportunities/{card['id']}"
    funnel.move(world.operator, card, 2)
    lost = world.operator.post(f"{url}/lose", json={"loss_reason_id": funnel.reasons[0]["id"]})
    assert lost.json()["status"] == "lost"
    assert lost.json()["stage_id"] == funnel.stages[2]["id"]
    assert funnel.move(world.operator, card, 3, origin=2).status_code == 409
    board = world.operator.get(f"{funnel.url}/pipelines/{funnel.id}/board").json()
    assert sum(c["count"] for c in board) == 0
    listed = world.operator.get(f"{funnel.url}/opportunities?status=lost").json()
    assert [o["id"] for o in listed] == [card["id"]]
    reopened = world.operator.post(f"{url}/reopen").json()
    assert reopened["status"] == "open" and reopened["loss_reason_id"] is None
    assert reopened["stage_id"] == funnel.stages[2]["id"]


def test_two_people_moving_the_same_card_do_not_overwrite_each_other(world, funnel, card):
    with ThreadPoolExecutor(4) as pool:
        results = list(
            pool.map(
                lambda who, target: funnel.move(who, card, target).status_code,
                [world.operator, world.manager, world.superadmin, world.manager],
                [1, 2, 3, 4],
            )
        )
    assert sorted(results) == [200, 409, 409, 409]


def test_operator_only_changes_own_or_unassigned_cards(world, funnel, card):
    url = f"{funnel.url}/opportunities/{card['id']}"
    other = world.both_operator
    assert other.get(url).status_code == 200  # vê o funil inteiro da clínica
    assert funnel.move(other, card, 1).status_code == 403
    assert other.put(url, json={"title": "x"}).status_code == 403
    assert other.put(f"{url}/owner", json={"owner_id": None}).status_code == 403
    reason = {"loss_reason_id": funnel.reasons[0]["id"]}
    assert other.post(f"{url}/lose", json=reason).status_code == 403

    assert world.operator.put(f"{url}/owner", json={"owner_id": None}).json()["owner_id"] is None
    claimed = funnel.move(other, card, 1).json()
    assert claimed["owner_name"] == "ambas"
    assert funnel.move(world.operator, card, 2, origin=1).status_code == 403


def test_staff_assigns_only_operators_of_the_organization(world, funnel, card):
    url = f"{funnel.url}/opportunities/{card['id']}/owner"
    operators = world.manager.get(f"{funnel.url}/operators").json()
    ids = {o["name"]: o["id"] for o in operators}
    assert set(ids) == {"ambas", "operador"}
    assert world.manager.put(url, json={"owner_id": ids["ambas"]}).json()["owner_name"] == "ambas"
    me = world.client.get("/auth/me").json()["id"]
    assert world.manager.put(url, json={"owner_id": me}).status_code == 400
    assert world.both_operator.put(url, json={"owner_id": ids["operador"]}).status_code == 403


def test_history_tells_who_owned_it_and_what_changed(world, funnel, card):
    url = f"{funnel.url}/opportunities/{card['id']}"
    ids = {o["name"]: o["id"] for o in world.manager.get(f"{funnel.url}/operators").json()}
    for owner in ("ambas", "ambas", None):  # repetir não gera outro registro
        body = {"owner_id": ids.get(owner)}
        assert world.manager.put(f"{url}/owner", json=body).status_code == 200
    body = {"title": card["title"], "value_cents": 123_456_789}
    edited = world.both_operator.put(url, json=body).json()
    assert (edited["value_cents"], edited["owner_name"]) == (123_456_789, "ambas")
    history = world.manager.get(url).json()["history"]
    assert [(e["kind"], e["note"]) for e in history[:-1]] == [
        ("edited", "Valor: de R$ 4.800,00 para R$ 1.234.567,89"),
        ("owner_changed", "De ambas para ninguém"),
        ("owner_changed", "De operador para ambas"),
    ]


def test_repeated_submission_does_not_duplicate(world, funnel):
    body = funnel.body()
    url = f"{funnel.url}/opportunities"
    assert world.operator.post(url, json=body).status_code == 201
    assert world.operator.post(url, json=body).status_code == 409
    assert len(world.operator.get(url).json()) == 1


def test_editing_a_pipeline(world, funnel, card):
    url = f"{funnel.url}/pipelines/{funnel.id}"
    stages = [{k: s[k] for k in ("id", "name", "won")} for s in funnel.stages]

    def put(stages, active=True):
        return world.manager.put(url, json={"name": "Leads", "active": active, "stages": stages})

    assert put(stages[1:]).status_code == 409  # a primeira tem uma oportunidade aberta
    assert put(stages, active=False).status_code == 409
    changed = put([stages[0], {"name": "Triagem"}, *stages[2:]])
    assert changed.status_code == 200, changed.text
    names = [s["name"] for s in changed.json()["stages"]]
    assert names[:3] == [stages[0]["name"], "Triagem", stages[2]["name"]]
    assert funnel.move(world.operator, card, 1).status_code == 400  # etapa removida

    assert put([]).status_code == 400
    assert put([*stages[:1], *stages[:1]]).status_code == 400
    assert put([{"id": str(uuid.uuid4()), "name": "Falsa"}]).status_code == 400
    assert put([stages[0] | {"won": True}, *stages[2:]]).status_code == 400


def test_a_stale_pipeline_edit_does_not_erase_the_other_one(world, funnel):
    url = f"{funnel.url}/pipelines/{funnel.id}"
    stages = [{k: s[k] for k in ("id", "name", "won", "appointment")} for s in funnel.stages]
    opened = {"name": funnel.name, "stages": stages}

    def put(client, stages, seen, name=funnel.name):
        body = {"name": name, "active": True, "stages": stages, "seen": seen}
        return client.put(url, json=body)

    added = [*stages[:-1], {"name": "Retorno"}, stages[-1]]
    saved = put(world.manager, added, opened)
    assert saved.status_code == 200
    # A segunda pessoa abriu antes: sem o aviso, "Retorno" seria removida.
    assert put(world.superadmin, stages, opened, "Outro").status_code == 409
    current = world.manager.get(f"{funnel.url}/pipelines").json()[0]
    assert "Retorno" in [s["name"] for s in current["stages"]]
    again = {"name": current["name"], "stages": current["stages"]}
    assert put(world.superadmin, stages, again, "Outro").json()["name"] == "Outro"


def test_only_staff_configures_the_organization(world, funnel):
    for user in (world.operator, world.client):
        new = {"name": "Meu", "stages": [{"name": "A"}]}
        assert user.post(f"{funnel.url}/pipelines", json=new).status_code == 403
        assert user.post(f"{funnel.url}/loss-reasons", json={"name": "X"}).status_code == 403
        assert user.get(f"{funnel.url}/operators").status_code == 403
    assert world.manager.post(f"{funnel.url}/pipelines", json=new).status_code == 201
    assert world.manager.post(f"{funnel.url}/pipelines", json=new).status_code == 409


def test_client_only_reads(world, funnel, card):
    url = f"{funnel.url}/opportunities"
    assert world.client.get(url).json()[0]["title"] == "Implante"
    assert world.client.post(url, json=funnel.body()).status_code == 403
    assert world.client.put(f"{url}/{card['id']}", json={"title": "x"}).status_code == 403
    assert funnel.move(world.client, card, 1).status_code == 403


def test_no_route_of_another_organization_answers(app, world, funnel, card):
    """Percorre todas as rotas de clínica, inclusive as que forem criadas no futuro."""
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith("/organizations/{organization_id}"):
            continue
        real = path.replace("{organization_id}", str(world.sorriso.id))
        real = real.replace("{opportunity_id}", card["id"]).replace("{pipeline_id}", funnel.id)
        real = re.sub(r"{\w+}", funnel.contact_id, real)
        for method in methods:
            response = world.other_client.request(method.upper(), real)
            assert response.status_code in (403, 404), (method, path)
            assert "Marina" not in response.text
            checked += 1
    assert checked >= 20


def test_records_of_two_organizations_cannot_be_mixed(world, funnel, card, db):
    other = load(world.manager, f"/organizations/{world.pele.id}")
    both = world.both_operator
    url = f"{funnel.url}/opportunities"
    assert both.post(url, json=funnel.body(contact_id=other.contact_id)).status_code == 400
    assert both.post(url, json=funnel.body(pipeline_id=other.id)).status_code == 400
    crossed = {"from_stage_id": funnel.stages[0]["id"], "to_stage_id": other.stages[1]["id"]}
    assert world.operator.post(f"{url}/{card['id']}/move", json=crossed).status_code == 400
    assert both.get(f"{other.url}/opportunities/{card['id']}").status_code == 404
    assert both.get(f"{other.url}/pipelines/{funnel.id}/board").status_code == 404
    # Mesmo que a API falhasse, o banco recusa a mistura.
    as_staff(db)
    with pytest.raises(IntegrityError):
        db.execute(
            text("UPDATE opportunities SET contact_id = :contact"), {"contact": other.contact_id}
        )


def test_deactivated_organization_is_read_only_for_staff(world, funnel, card):
    world.manager.put(funnel.url + "/active", json={"active": False})
    assert world.manager.get(f"{funnel.url}/opportunities").status_code == 200
    assert funnel.move(world.manager, card, 1).status_code == 409
    assert world.operator.get(f"{funnel.url}/opportunities").status_code == 404


def test_opportunity_title_is_encrypted_and_history_cannot_change(world, card, db):
    as_staff(db)
    assert "Implante" not in str(db.execute(text("SELECT * FROM opportunities")).all())
    for statement in ("DELETE FROM opportunity_events", "UPDATE opportunity_events SET kind='x'"):
        with pytest.raises(Exception, match="permission denied"):
            db.execute(text(statement))
        db.rollback()
