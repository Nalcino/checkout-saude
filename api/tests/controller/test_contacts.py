import uuid

import pytest
from sqlalchemy import text

from tests.conftest import as_staff

MARINA = {"name": "Marina Lópes", "phone": "+55 (11) 95555-0142", "email": "Marina@Exemplo.com"}


@pytest.fixture
def url(world):
    return f"/organizations/{world.sorriso.id}/contacts"


def test_contact_is_saved_and_found_in_every_way(world, url):
    created = world.operator.post(url, json=MARINA)
    assert created.status_code == 201, created.text
    contact = created.json()
    assert (contact["phone"], contact["email"]) == ("11955550142", "marina@exemplo.com")
    for query in (
        {"phone": "11 95555-0142"},
        {"email": "MARINA@exemplo.com"},
        {"name": "lopes mar"},
    ):
        found = world.operator.post(f"{url}/search", json=query).json()
        assert [c["id"] for c in found] == [contact["id"]], query
    assert world.operator.post(f"{url}/search", json={"name": "Pedro"}).json() == []


def test_contact_is_encrypted_and_its_indexes_do_not_match_across_organizations(world, url, db):
    other = f"/organizations/{world.pele.id}/contacts"
    assert world.manager.post(url, json=MARINA).status_code == 201
    assert world.manager.post(other, json=MARINA).status_code == 201
    as_staff(db)
    rows = db.execute(text("SELECT * FROM contacts")).mappings().all()
    stored = str([dict(r) for r in rows]).lower()
    for secret in ("marina", "95555", "exemplo.com"):
        assert secret not in stored
    assert rows[0]["phone_index"] != rows[1]["phone_index"]


def test_same_phone_is_refused_in_the_same_organization(world, url):
    assert world.operator.post(url, json=MARINA).status_code == 201
    repeated = world.operator.post(url, json=MARINA | {"name": "Outra"})
    assert repeated.status_code == 409
    assert repeated.json()["errors"][0]["field"] == "phone"


def test_editing_updates_the_search(world, url):
    contact = world.operator.post(url, json=MARINA).json()
    change = {"name": "Marina Dias", "phone": "11955550199"}
    assert world.operator.put(f"{url}/{contact['id']}", json=change).json()["email"] is None
    assert world.operator.post(f"{url}/search", json={"phone": MARINA["phone"]}).json() == []
    assert len(world.operator.post(f"{url}/search", json={"phone": change["phone"]}).json()) == 1


def test_client_reads_but_does_not_write(world, url):
    contact = world.operator.post(url, json=MARINA).json()
    assert world.client.get(f"{url}/{contact['id']}").status_code == 200
    assert world.client.post(url, json=MARINA).status_code == 403
    assert world.client.put(f"{url}/{contact['id']}", json=MARINA).status_code == 403


def test_a_contact_cannot_be_reached_through_another_organization(world, url):
    contact = world.operator.post(url, json=MARINA).json()
    # Quem acessa as duas clínicas também não pode misturá-las pela URL.
    crossed = f"/organizations/{world.pele.id}/contacts/{contact['id']}"
    assert world.both_operator.get(crossed).status_code == 404
    assert world.both_operator.put(crossed, json=MARINA).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Sem contato"},
        {"name": "Ana", "phone": "123"},
        {"name": "Ana", "email": "invalido"},
        {"name": "", "phone": "11955550142"},
        MARINA | {"organization_id": str(uuid.uuid4())},
    ],
)
def test_invalid_contacts_are_refused(world, url, body):
    assert world.operator.post(url, json=body).status_code == 400


def test_search_needs_exactly_one_field(world, url):
    assert world.operator.post(f"{url}/search", json={}).status_code == 400
    both = {"name": "Marina", "phone": "11955550142"}
    assert world.operator.post(f"{url}/search", json=both).status_code == 400


def test_pagination(world, url):
    ids = [
        world.operator.post(url, json={"name": f"C{i}", "phone": f"1195555010{i}"}).json()["id"]
        for i in range(3)
    ]
    first = world.operator.get(f"{url}?limit=2").json()
    rest = world.operator.get(f"{url}?limit=2&before={first[-1]['id']}").json()
    assert [c["id"] for c in first + rest] == ids[::-1]


def test_reading_personal_data_is_audited(world, url, db):
    contact = world.operator.post(url, json=MARINA).json()
    world.client.get(f"{url}/{contact['id']}")
    actions = db.scalars(text("SELECT action FROM audit_logs")).all()
    assert {"contact.created", "contact.viewed"} <= set(actions)
