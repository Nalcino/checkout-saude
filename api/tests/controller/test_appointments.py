import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import set_actor
from tests.conftest import as_staff
from tests.controller.test_crm import card, funnel, load  # noqa: F401

BASE = (datetime.now(UTC) + timedelta(days=5)).replace(hour=15, minute=0, second=0, microsecond=0)


def at(hours: float = 0) -> str:
    return (BASE + timedelta(hours=hours)).isoformat()


@pytest.fixture
def helena(world, funnel):  # noqa: F811
    created = world.manager.post(f"{funnel.url}/professionals", json={"name": "Dra. Helena"})
    assert created.status_code == 201, created.text
    return created.json()


@pytest.fixture
def book(world, funnel, card, helena):  # noqa: F811
    def post(client=world.operator, opportunity=card, **changes):
        body = {
            "request_id": str(uuid.uuid4()),
            "professional_id": helena["id"],
            "starts_at": at(),
            "minutes": 30,
        } | changes
        url = f"{funnel.url}/opportunities/{opportunity['id']}/appointments"
        return client.post(url, json=body)

    return post


@pytest.fixture
def another(world, funnel):  # noqa: F811
    def create(client=world.operator):
        return client.post(f"{funnel.url}/opportunities", json=funnel.body()).json()

    return create


@pytest.fixture
def mark(world, funnel):  # noqa: F811
    def put(appointment, status, client=world.operator, **changes):
        body = {"status": status, "seen_at": appointment["starts_at"]} | changes
        return client.put(f"{funnel.url}/appointments/{appointment['id']}/status", json=body)

    return put


@pytest.fixture
def detail(world, funnel, card):  # noqa: F811
    def get(opportunity=card):
        return world.client.get(f"{funnel.url}/opportunities/{opportunity['id']}").json()

    return get


@pytest.fixture
def happened(owner_engine):
    """Leva a consulta para o passado: a API só marca no futuro."""

    def back(appointment, days=10):
        with owner_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE appointments SET starts_at = starts_at - :by, ends_at = ends_at - :by"
                    " WHERE id = :id"
                ),
                {"by": timedelta(days=days), "id": appointment["id"]},
            )
        start = datetime.fromisoformat(appointment["starts_at"]) - timedelta(days=days)
        return appointment | {"starts_at": start.isoformat()}

    return back


def stage_of(funnel, found):  # noqa: F811
    here = found["opportunity"]["stage_id"]
    return next(s["name"] for s in funnel.stages if s["id"] == here)


def test_booking_moves_the_card_and_asks_for_the_confirmation(funnel, book, detail):  # noqa: F811
    assert book().status_code == 201
    found = detail()
    assert stage_of(funnel, found) == "Agendado"
    [task] = found["tasks"]  # o primeiro contato foi feito: a pessoa marcou
    assert task["title"] == "Ligar para confirmar a consulta"
    assert datetime.fromisoformat(task["due_at"]) == BASE - timedelta(days=1)
    assert task["sla_minutes"] is None
    assert datetime.fromisoformat(found["opportunity"]["appointment_at"]) == BASE
    [appointment] = found["appointments"]
    assert (appointment["professional_name"], appointment["minutes"]) == ("Dra. Helena", 30)
    booked = next(e for e in found["history"] if e["kind"] == "appt_scheduled")
    assert (booked["note"], booked["actor_name"]) == ("Dra. Helena", "operador")
    assert datetime.fromisoformat(booked["appointment_at"]) == BASE


def test_from_confirmed_to_attended(funnel, book, mark, detail, happened):  # noqa: F811
    appointment = book().json()
    assert mark(appointment, "attended").status_code == 409  # ainda não aconteceu
    assert mark(appointment, "confirmed").json()["status"] == "confirmed"
    assert mark(appointment, "confirmed").status_code == 200  # clique repetido
    found = detail()
    assert (stage_of(funnel, found), found["tasks"]) == ("Confirmado", [])
    assert [e["kind"] for e in found["history"]].count("appt_confirmed") == 1
    past = happened(appointment)
    assert mark(past, "canceled").status_code == 409  # senão uma falta sumiria dos números
    assert mark(past, "attended").status_code == 200
    found = detail()
    assert stage_of(funnel, found) == "Compareceu"
    assert found["opportunity"]["appointment_at"] is None


def test_a_miss_asks_to_rebook_and_the_next_booking_keeps_it_on_record(
    funnel,  # noqa: F811
    book,
    mark,
    detail,
    happened,
):
    missed = happened(book().json())
    assert mark(missed, "missed").status_code == 200
    found = detail()
    assert stage_of(funnel, found) == "Qualificado"
    assert [t["title"] for t in found["tasks"]] == ["Remarcar a consulta"]
    # A tarefa não pode nascer atrasada.
    assert datetime.fromisoformat(found["tasks"][0]["due_at"]) > datetime.now(UTC)
    assert book(starts_at=at(2)).status_code == 201
    found = detail()
    assert stage_of(funnel, found) == "Agendado"
    assert [t["title"] for t in found["tasks"]] == ["Ligar para confirmar a consulta"]
    assert [a["status"] for a in found["appointments"]] == ["scheduled", "missed"]
    # Corrigir a antiga não mexe com a que está marcada.
    assert mark(missed, "attended").status_code == 200
    found = detail()
    assert (stage_of(funnel, found), len(found["tasks"])) == ("Agendado", 1)


def test_canceling_frees_the_slot(funnel, book, mark, detail, another):  # noqa: F811
    appointment = book().json()
    assert book(opportunity=another()).status_code == 409
    assert mark(appointment, "canceled").status_code == 200
    found = detail()
    assert (stage_of(funnel, found), found["appointments"]) == ("Qualificado", [])
    assert [t["title"] for t in found["tasks"]] == ["Remarcar a consulta"]
    assert mark(appointment, "confirmed").status_code == 409
    assert book(opportunity=another()).status_code == 201


def test_rescheduling_asks_for_a_new_confirmation(world, funnel, book, mark, detail):  # noqa: F811
    appointment = book().json()
    mark(appointment, "confirmed")
    url = f"{funnel.url}/appointments/{appointment['id']}"
    slot = {"professional_id": appointment["professional_id"], "minutes": 60}
    body = slot | {"starts_at": at(0.25), "seen_at": appointment["starts_at"]}
    moved = world.operator.put(url, json=body)  # encosta no próprio horário antigo
    assert (moved.status_code, moved.json()["status"]) == (200, "scheduled")
    found = detail()
    assert stage_of(funnel, found) == "Agendado"
    assert [t["title"] for t in found["tasks"]] == ["Ligar para confirmar a consulta"]
    # Quem ainda via o horário antigo não confirma nem remarca às cegas.
    assert mark(appointment, "confirmed").status_code == 409
    assert world.operator.put(url, json=body).status_code == 409


def test_a_past_appointment_is_not_rescheduled(world, funnel, book, happened):  # noqa: F811
    past = happened(book().json())
    body = {
        "professional_id": past["professional_id"],
        "starts_at": at(1),
        "minutes": 30,
        "seen_at": past["starts_at"],
    }
    url = f"{funnel.url}/appointments/{past['id']}"
    assert world.operator.put(url, json=body).status_code == 409


def test_a_professional_is_never_double_booked(world, funnel, book, another):  # noqa: F811
    cards = [another() for _ in range(6)]
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda c: book(opportunity=c), cards))
    assert sorted(r.status_code for r in results) == [201] + [409] * 5
    refused = next(r for r in results if r.status_code == 409).json()["errors"][0]
    assert refused["field"] == "starts_at" and "horário" in refused["message"]
    free = next(c for c, r in zip(cards, results, strict=True) if r.status_code == 409)
    assert book(opportunity=free, starts_at=at(0.25)).status_code == 409
    assert book(opportunity=free, starts_at=at(0.5)).status_code == 201  # logo em seguida
    other = world.manager.post(f"{funnel.url}/professionals", json={"name": "Dr. Caio"}).json()
    assert book(opportunity=another(), professional_id=other["id"]).status_code == 201


def test_one_upcoming_appointment_per_opportunity(book):
    same = {"request_id": str(uuid.uuid4())}
    assert book(**same).status_code == 201
    assert book(starts_at=at(3), **same).status_code == 409
    assert "já tem uma consulta" in book(starts_at=at(3)).json()["errors"][0]["message"]


@pytest.mark.parametrize(
    "change",
    [
        {"starts_at": "2024-01-04T18:00:00Z"},
        {"starts_at": "2030-01-04T18:00:00"},  # sem fuso, a hora seria ambígua
        {"minutes": 0},
        {"minutes": 721},
        {"professional_id": str(uuid.uuid4())},
        {"status": "attended"},
    ],
)
def test_invalid_appointments_are_refused(book, change):
    assert book(**change).status_code in (400, 422)


def test_losing_cancels_the_appointment(world, funnel, card, book, detail, happened, another):  # noqa: F811
    book()
    lose = {"loss_reason_id": funnel.reasons[0]["id"]}
    url = f"{funnel.url}/opportunities/{card['id']}"
    assert world.operator.post(f"{url}/lose", json=lose).status_code == 200
    kinds = [e["kind"] for e in detail()["history"]]
    assert kinds[:2] == ["lost", "appt_canceled"]
    assert book().status_code == 409  # precisa reabrir antes
    other = another()
    happened(book(opportunity=other).json())
    url = f"{funnel.url}/opportunities/{other['id']}"
    assert world.operator.post(f"{url}/lose", json=lose).status_code == 409


def test_who_can_change_the_agenda(world, funnel, card, helena, book, mark):  # noqa: F811
    for user in (world.both_operator, world.client):
        assert book(user).status_code == 403
    appointment = book().json()
    for user in (world.both_operator, world.client):
        assert mark(appointment, "confirmed", user).status_code == 403
        found = user.get(f"{funnel.url}/appointments", params={"start": at(-1), "end": at(1)})
        assert [a["contact_name"] for a in found.json()] == ["Marina"]
    professional = f"{funnel.url}/professionals"
    for user in (world.operator, world.client):
        assert len(user.get(professional).json()) == 1
        assert user.post(professional, json={"name": "x"}).status_code == 403
        change = {"name": "x", "active": True}
        assert user.put(f"{professional}/{helena['id']}", json=change).status_code == 403


def test_agenda_shows_only_the_period(world, funnel, book, another):  # noqa: F811
    book(opportunity=another(), starts_at=at(24))
    book()
    url = f"{funnel.url}/appointments"
    day = world.operator.get(url, params={"start": at(), "end": at(24)}).json()
    assert [datetime.fromisoformat(a["starts_at"]) for a in day] == [BASE]
    assert len(world.operator.get(url, params={"start": at(), "end": at(25)}).json()) == 2
    for end in (at(-1), at(24 * 46)):
        assert world.operator.get(url, params={"start": at(), "end": end}).status_code == 400


def test_professionals(world, funnel, helena, book, mark):  # noqa: F811
    url = f"{funnel.url}/professionals"
    assert world.manager.post(url, json={"name": "DRA. HELENA"}).status_code == 409
    appointment = book().json()
    off = {"name": "Dra. Helena", "active": False}
    assert world.manager.put(f"{url}/{helena['id']}", json=off).status_code == 409
    mark(appointment, "canceled")
    assert world.manager.put(f"{url}/{helena['id']}", json=off).status_code == 200
    assert book().status_code == 400


def test_stages_follow_the_agenda_by_mark_not_by_name(world, funnel, book, detail):  # noqa: F811
    stages = [dict(s) for s in funnel.stages]
    assert [s["appointment"] for s in stages if s["appointment"]] == [
        "scheduled",
        "confirmed",
        "attended",
    ]
    stages[3]["name"] = "Com hora marcada"
    url = f"{funnel.url}/pipelines/{funnel.id}"
    body = {"name": funnel.name, "active": True, "stages": stages}
    assert world.manager.put(url, json=body).status_code == 200
    book()
    assert detail()["opportunity"]["stage_id"] == stages[3]["id"]
    stages[4]["appointment"] = "scheduled"
    assert world.manager.put(url, json=body).status_code == 400


def test_dashboard_counts_misses(world, funnel, book, mark, another, happened):  # noqa: F811
    results = ["attended", "missed", None]
    for index, result in enumerate(results):
        past = happened(book(opportunity=another(), starts_at=at(index)).json())
        if result:
            mark(past, result).raise_for_status()
    book(opportunity=another())  # futura: não entra
    now = datetime.now(UTC)
    params = {
        "start": (now - timedelta(days=30)).isoformat(),
        "end": (now + timedelta(days=1)).isoformat(),
    }
    url = f"{funnel.url}/pipelines/{funnel.id}/dashboard"
    found = world.client.get(url, params=params).json()
    assert found["visits"] == {"attended": 1, "missed": 1, "unrecorded": 1}


def test_the_agenda_does_not_cross_organizations(world, funnel, helena, book, mark, db):  # noqa: F811
    appointment = book().json()
    other = load(world.manager, f"/organizations/{world.pele.id}")
    both = world.both_operator
    period = {"start": at(-1), "end": at(1)}
    assert both.get(f"{other.url}/appointments", params=period).json() == []
    assert both.get(f"{other.url}/professionals").json() == []
    body = {"status": "confirmed", "seen_at": appointment["starts_at"]}
    crossed = f"{other.url}/appointments/{appointment['id']}"
    assert both.put(f"{crossed}/status", json=body).status_code == 404
    theirs = both.post(f"{other.url}/opportunities", json=other.body()).json()
    slot = {
        "request_id": str(uuid.uuid4()),
        "professional_id": helena["id"],  # de outra clínica
        "starts_at": at(5),
        "minutes": 30,
    }
    url = f"{other.url}/opportunities/{theirs['id']}/appointments"
    assert both.post(url, json=slot).status_code == 400

    set_actor(db, uuid.uuid4(), all_organizations=False)  # alguém sem nenhuma clínica
    assert db.execute(text("SELECT * FROM appointments")).all() == []
    assert db.execute(text("SELECT * FROM professionals")).all() == []
    as_staff(db)
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE appointments SET organization_id = :o"), {"o": world.pele.id})
    db.rollback()
    as_staff(db)
    with pytest.raises(Exception, match="permission denied"):
        db.execute(text("DELETE FROM appointments"))
