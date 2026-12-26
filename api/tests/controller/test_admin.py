import pytest

from tests.conftest import PASSWORD


def seller_id(admin):
    return next(u["id"] for u in admin.get("/admin/users").json() if u["name"] == "seller")


def professional(admin, **changes):
    profile = {
        "specialty": "Dermatologia",
        "seller_id": seller_id(admin),
        "commission_bps": 800,
        "platform_fee_bps": 200,
    }
    return {
        "name": "Lívia",
        "email": "livia@exemplo.com",
        "role": "professional",
        "professional": profile | changes,
    }


def test_admin_creates_a_professional_who_can_log_in(people, client, login):
    admin = people["admin"]
    response = admin.post("/admin/users", json=professional(admin))
    assert response.status_code == 201
    assert "password" not in response.text
    body = {"token": response.json()["invite_token"], "password": PASSWORD}
    assert client.post("/auth/accept-invite", json=body).status_code == 204
    assert (
        login("livia@exemplo.com").get("/auth/me").json()["professional"]["commission_bps"] == 800
    )
    assert admin.post("/admin/users", json=professional(admin)).status_code == 409


def test_professional_needs_a_real_seller(people):
    admin = people["admin"]
    me = admin.get("/auth/me").json()["id"]
    body = professional(admin, seller_id=me)
    assert admin.post("/admin/users", json=body).status_code == 400


@pytest.mark.parametrize("who", ["professional", "seller"])
def test_only_admin_manages_accounts(people, who):
    user = people[who]
    me = user.get("/auth/me").json()["id"]
    assert user.get("/admin/users").status_code == 403
    assert user.post("/admin/users", json={}).status_code == 403
    assert user.post(f"/admin/users/{me}/invite").status_code == 403
    assert user.put(f"/admin/users/{me}/active", json={"active": True}).status_code == 403


def test_deactivation_ends_access_immediately(people, client):
    admin, seller = people["admin"], people["seller"]
    url = f"/admin/users/{seller_id(admin)}/active"
    assert admin.put(url, json={"active": False}).status_code == 200
    assert seller.get("/auth/me").status_code == 401
    body = {"email": "seller@exemplo.com", "password": PASSWORD}
    assert client.post("/auth/login", json=body).status_code == 401


def test_admin_cannot_deactivate_itself(people):
    admin = people["admin"]
    me = admin.get("/auth/me").json()["id"]
    assert admin.put(f"/admin/users/{me}/active", json={"active": False}).status_code == 409
