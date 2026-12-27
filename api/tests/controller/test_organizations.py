import uuid

import pytest


def names(client):
    return [o["name"] for o in client.get("/organizations").json()]


def test_each_role_sees_only_its_organizations(world):
    assert names(world.superadmin) == names(world.manager) == ["Pele", "Sorriso"]
    assert names(world.both_operator) == ["Pele", "Sorriso"]
    assert names(world.operator) == names(world.client) == ["Sorriso"]
    assert names(world.other_client) == ["Pele"]


@pytest.mark.parametrize("who", ["operator", "client"])
def test_another_organization_looks_like_it_does_not_exist(world, who):
    user = getattr(world, who)
    assert user.get(f"/organizations/{world.sorriso.id}").status_code == 200
    foreign = user.get(f"/organizations/{world.pele.id}")
    missing = user.get(f"/organizations/{uuid.uuid4()}")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


@pytest.mark.parametrize("who", ["both_operator", "client"])
def test_only_staff_manages_organizations(world, who):
    user, url = getattr(world, who), f"/organizations/{world.sorriso.id}"
    assert user.post("/organizations", json={"name": "Nova"}).status_code == 403
    assert user.put(url, json={"name": "Nova"}).status_code == 403
    assert user.put(f"{url}/active", json={"active": False}).status_code == 403


def test_manager_creates_and_renames(world):
    created = world.manager.post("/organizations", json={"name": "  Visão  "})
    assert created.status_code == 201
    assert created.json()["name"] == "Visão"
    url = f"/organizations/{created.json()['id']}"
    assert world.manager.put(url, json={"name": "Visão Clara"}).json()["name"] == "Visão Clara"
    assert world.manager.put(url, json={"name": "sorriso"}).status_code == 409
    assert world.manager.post("/organizations", json={"name": "SORRISO"}).status_code == 409


def test_deactivation_cuts_access_and_can_be_undone(world):
    url = f"/organizations/{world.sorriso.id}/active"
    assert world.manager.put(url, json={"active": False}).status_code == 200
    assert names(world.client) == names(world.operator) == []
    assert world.client.get("/auth/me").json()["organizations"] == []
    assert names(world.manager) == ["Pele", "Sorriso"]
    assert world.manager.put(url, json={"active": True}).status_code == 200
    assert names(world.client) == ["Sorriso"]


@pytest.mark.parametrize("name", ["", "   ", "a\u0000b", "x" * 121])
def test_invalid_names_are_refused(world, name):
    response = world.manager.post("/organizations", json={"name": name})
    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "name"
