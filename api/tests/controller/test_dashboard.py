from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.service.crm_rules import reached_by_stage
from tests.controller.test_crm import funnel, load  # noqa: F401

NOW = datetime.now(UTC)
MONTH = {
    "start": (NOW - timedelta(days=30)).isoformat(),
    "end": (NOW + timedelta(days=1)).isoformat(),
}


@pytest.fixture
def dashboard(world, funnel):  # noqa: F811
    def get(client=world.manager, **params):
        response = client.get(
            f"{funnel.url}/pipelines/{funnel.id}/dashboard", params=MONTH | params
        )
        assert response.status_code == 200, response.text
        return response.json()

    return get


@pytest.fixture
def add(world, funnel):  # noqa: F811
    def create(client=world.operator, **changes):
        response = client.post(f"{funnel.url}/opportunities", json=funnel.body(**changes))
        assert response.status_code == 201, response.text
        return response.json()

    return create


@pytest.fixture
def shift(owner_engine):
    """Leva uma oportunidade para o passado. O usuário da API não pode mexer no histórico."""

    def back(card, days):
        with owner_engine.begin() as connection:
            for statement in (
                "UPDATE opportunities SET created_at = created_at - :by,"
                " closed_at = closed_at - :by WHERE id = :id",
                "UPDATE opportunity_events SET at = at - :by WHERE opportunity_id = :id",
            ):
                connection.execute(text(statement), {"by": timedelta(days=days), "id": card["id"]})

    return back


def test_empty_pipeline_has_no_numbers(dashboard, funnel):  # noqa: F811
    empty = dashboard()
    assert (empty["leads"], empty["sales"]["count"], empty["attended"]) == (0, 0, 0)
    assert empty["first_attendance_seconds"] is None
    assert [s["leads"] for s in empty["funnel"]] == [0] * len(funnel.stages)
    assert empty["sources"] == empty["losses"] == empty["operators"] == []


def test_sales_and_leads_belong_to_their_own_dates(world, funnel, dashboard, add, shift):  # noqa: F811
    recent, old, late = add(), add(value_cents=100_000), add(value_cents=None)
    shift(old, 40)  # entrou e fechou no período anterior
    funnel.move(world.operator, recent, -1)
    shift(late, 45)  # entrou antes, mas só fecha agora
    funnel.move(world.operator, late, -1)
    funnel.move(world.operator, old, -1)
    shift(old, 0)
    found = dashboard()
    assert (found["leads"], found["previous_leads"]) == (1, 2)
    assert found["sales"] == {"count": 3, "value_cents": 580_000, "with_value": 2}
    assert found["sources"] == [{"name": None, "leads": 1, "won": 1, "value_cents": 480_000}]


def test_previous_sales_are_compared(world, funnel, dashboard, add, shift):  # noqa: F811
    sold = add()
    funnel.move(world.operator, sold, -1)
    shift(sold, 40)
    found = dashboard()
    assert found["sales"]["count"] == 0
    assert found["previous_sales"] == {"count": 1, "value_cents": 480_000, "with_value": 1}


def test_funnel_keeps_progress_but_not_an_undone_sale(world, funnel, dashboard, add):  # noqa: F811
    add()  # parado na entrada
    jumped = add()
    funnel.move(world.operator, jumped, 3)  # pulou etapas
    returned = add()
    funnel.move(world.operator, returned, 2)
    funnel.move(world.operator, returned, 0, origin=2)
    undone = add()
    funnel.move(world.operator, undone, -1)
    funnel.move(world.operator, undone, 1, origin=-1)
    reached = [s["leads"] for s in dashboard()["funnel"]]
    assert reached == [4, 3, 2, 1, 0, 0, 0]


def test_attendance_ignores_what_is_not_attendance(world, funnel, dashboard, add, shift):  # noqa: F811
    url = f"{funnel.url}/opportunities"
    add()
    edited = add()
    world.operator.put(f"{url}/{edited['id']}", json={"title": "x", "value_cents": 1})
    noted = add()
    shift(noted, 2)
    world.operator.post(f"{url}/{noted['id']}/notes", json={"text": "Liguei"})
    world.operator.post(f"{url}/{noted['id']}/notes", json={"text": "De novo"})
    found = dashboard()
    assert found["attended"] == 1
    assert found["first_attendance_seconds"] == pytest.approx(2 * 86_400, abs=30)


def test_losses_by_reason_leave_when_reopened(world, funnel, dashboard, add):  # noqa: F811
    url = f"{funnel.url}/opportunities"
    cards = [add() for _ in range(4)]
    for card, reason in zip(cards, (0, 1, 1, 0), strict=True):
        body = {"loss_reason_id": funnel.reasons[reason]["id"]}
        world.operator.post(f"{url}/{card['id']}/lose", json=body).raise_for_status()
    world.operator.post(f"{url}/{cards[3]['id']}/reopen").raise_for_status()
    names = [funnel.reasons[1]["name"], funnel.reasons[0]["name"]]
    assert dashboard()["losses"] == [
        {"reason": names[0], "count": 2},
        {"reason": names[1], "count": 1},
    ]


def test_operator_performance_is_only_for_staff(world, funnel, dashboard, add):  # noqa: F811
    funnel.move(world.operator, add(), -1)
    add()
    add(world.manager)
    assert dashboard()["operators"] == [
        {"name": "operador", "open": 1, "won": 1, "value_cents": 480_000},
        {"name": None, "open": 1, "won": 0, "value_cents": 0},
    ]
    for user in (world.operator, world.client):
        found = dashboard(user)
        assert found["operators"] is None and found["leads"] == 3


def test_each_pipeline_and_organization_has_its_own_numbers(world, funnel, dashboard, add):  # noqa: F811
    add()
    other = load(world.manager, f"/organizations/{world.pele.id}")
    mine = other.url + f"/pipelines/{other.id}/dashboard"
    assert world.both_operator.get(mine, params=MONTH).json()["leads"] == 0
    second = world.manager.get(f"{funnel.url}/pipelines").json()[1]["id"]
    url = f"{funnel.url}/pipelines/{second}/dashboard"
    assert world.manager.get(url, params=MONTH).json()["leads"] == 0
    crossed = f"{other.url}/pipelines/{funnel.id}/dashboard"
    assert world.both_operator.get(crossed, params=MONTH).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"end": MONTH["start"]},
        {"start": (NOW - timedelta(days=800)).isoformat()},
        {"start": "2026-01-01"},
        {"start": "ontem"},
    ],
)
def test_invalid_periods_are_refused(world, funnel, change):  # noqa: F811
    url = f"{funnel.url}/pipelines/{funnel.id}/dashboard"
    assert world.manager.get(url, params=MONTH | change).status_code == 400


def test_a_removed_stage_does_not_lose_the_lead():
    # Três leads: um estava só na etapa removida e não aparece em "furthest".
    assert reached_by_stage([0, 2, 3], {0: 1, 3: 1}, 3) == [3, 1, 1]
    assert reached_by_stage([], {}, 0) == []
