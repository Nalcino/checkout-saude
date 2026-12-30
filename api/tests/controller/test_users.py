import re
import uuid

import pytest

from tests.conftest import PASSWORD


def body(role, *organizations, email="nova@exemplo.com"):
    ids = [str(o.id) for o in organizations]
    return {"name": "Nova", "email": email, "role": role, "organization_ids": ids}


def id_of(world, email):
    return next(u["id"] for u in world.superadmin.get("/users").json() if u["email"] == email)


def test_new_operator_accepts_the_invite_and_sees_the_organization(world, client, login):
    created = world.manager.post("/users", json=body("operator", world.pele))
    assert created.status_code == 201
    accept = {"token": created.json()["invite_token"], "password": PASSWORD}
    assert client.post("/auth/accept-invite", json=accept).status_code == 204
    me = login("nova@exemplo.com").get("/auth/me").json()
    assert [o["name"] for o in me["organizations"]] == ["Pele"]
    assert world.manager.post("/users", json=body("operator", world.pele)).status_code == 409


@pytest.mark.parametrize("role", ["manager", "superadmin"])
def test_only_superadmin_creates_staff(world, role):
    assert world.manager.post("/users", json=body(role)).status_code == 403
    assert world.superadmin.post("/users", json=body(role)).status_code == 201


@pytest.mark.parametrize("email", ["raiz@exemplo.com", "gestora@exemplo.com"])
def test_manager_cannot_take_over_staff_accounts(world, email):
    target = f"/users/{id_of(world, email)}"
    manager = world.manager
    assert manager.post(f"{target}/invite").status_code == 404
    assert manager.put(f"{target}/active", json={"active": False}).status_code == 404
    assert manager.put(f"{target}/organizations", json={"organization_ids": []}).status_code == 404
    assert email not in manager.get("/users").text


@pytest.mark.parametrize("who", ["both_operator", "client"])
def test_operators_and_clients_do_not_manage_accounts(world, who):
    user, target = getattr(world, who), f"/users/{id_of(world, 'operador@exemplo.com')}"
    assert user.get("/users").status_code == 403
    assert user.post("/users", json=body("client", world.sorriso)).status_code == 403
    assert user.post(f"{target}/invite").status_code == 403
    assert user.put(f"{target}/active", json={"active": False}).status_code == 403
    assert user.put(f"{target}/organizations", json={"organization_ids": []}).status_code == 403


def test_organization_rules_per_role(world):
    post = world.superadmin.post
    assert post("/users", json=body("client")).status_code == 400
    assert post("/users", json=body("client", world.sorriso, world.pele)).status_code == 400
    assert post("/users", json=body("manager", world.sorriso)).status_code == 400
    unknown = body("operator") | {"organization_ids": [str(uuid.uuid4())]}
    assert post("/users", json=unknown).status_code == 400


def test_changing_organizations_takes_effect_immediately(world):
    url = f"/users/{id_of(world, 'operador@exemplo.com')}/organizations"
    change = {"organization_ids": [str(world.pele.id)]}
    assert world.manager.put(url, json=change).status_code == 200
    assert [o["name"] for o in world.operator.get("/organizations").json()] == ["Pele"]
    assert world.operator.get(f"/organizations/{world.sorriso.id}").status_code == 404
    assert world.manager.put(url, json={"organization_ids": []}).status_code == 200
    assert world.operator.get("/organizations").json() == []


def test_deactivation_ends_access_immediately(world, client):
    url = f"/users/{id_of(world, 'operador@exemplo.com')}/active"
    assert world.manager.put(url, json={"active": False}).status_code == 200
    assert world.operator.get("/auth/me").status_code == 401
    attempt = {"email": "operador@exemplo.com", "password": PASSWORD}
    assert client.post("/auth/login", json=attempt).status_code == 401


def test_nobody_deactivates_the_own_account(world):
    url = f"/users/{id_of(world, 'raiz@exemplo.com')}/active"
    assert world.superadmin.put(url, json={"active": False}).status_code == 409


def test_every_route_requires_login_except_the_known_public_ones(app, client):
    # As do Google são de quem recebeu o link, e conferem o código ou o cookie da ida.
    google = {f"/google/{step}" for step in ("invitation", "start", "finish", "calendar")}
    public = {"/health", "/auth/login", "/auth/accept-invite"} | google
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if path in public:
            continue
        real = re.sub(r"{\w+}", str(uuid.uuid4()), path)
        for method in methods:
            assert client.request(method.upper(), real).status_code == 401, (method, path)
            checked += 1
    assert checked == 73


def test_invite_is_pending_until_accepted(world, client):
    created = world.manager.post(
        "/users", json={"name": "Nova", "email": "nova@exemplo.com", "role": "operator"}
    ).json()
    assert created["user"]["pending"] and created["valid_hours"] == 72

    def pending():
        found = world.manager.get("/users").json()
        return next(u["pending"] for u in found if u["email"] == "nova@exemplo.com")

    assert pending()
    accept = {"token": created["invite_token"], "password": "uma frase bem longa"}
    client.post("/auth/accept-invite", json=accept).raise_for_status()
    assert not pending()
