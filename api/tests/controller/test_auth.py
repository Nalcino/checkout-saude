from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app.config import get_settings
from app.model import AuthSession, Role
from app.service.user_service import UserService
from tests.conftest import HEADERS, PASSWORD


def attempt(client, email, password="senha errada 123"):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_cookie_is_protected(client, make_user):
    make_user("ana@exemplo.com", Role.SELLER)
    response = attempt(client, "ANA@exemplo.com", PASSWORD)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.cookies["session"] not in response.text
    assert client.get("/auth/me").json()["email"] == "ana@exemplo.com"


def test_login_does_not_reveal_which_emails_exist(client, make_user):
    make_user("ana@exemplo.com", Role.SELLER)
    wrong, unknown = attempt(client, "ana@exemplo.com"), attempt(client, "nao@exemplo.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_blocks_after_five_failures_even_with_the_right_password(client, make_user):
    make_user("ana@exemplo.com", Role.SELLER)
    assert [attempt(client, "ana@exemplo.com").status_code for _ in range(5)] == [401] * 5
    assert attempt(client, "ana@exemplo.com", PASSWORD).status_code == 429


def test_parallel_attempts_do_not_bypass_the_limit(client, make_user):
    make_user("ana@exemplo.com", Role.SELLER)
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: attempt(client, "ana@exemplo.com").status_code, range(12)))
    assert sorted(codes) == [401] * 5 + [429] * 7


def test_logout_revokes_the_session_on_the_server(people, app):
    seller = people["seller"]
    token = seller.cookies["session"]
    assert seller.post("/auth/logout").status_code == 204
    stolen = TestClient(app, headers=HEADERS, cookies={"session": token})
    assert stolen.get("/auth/me").status_code == 401


@pytest.mark.parametrize("column", ["last_seen_at", "expires_at"])
def test_old_sessions_expire(people, db, column):
    db.execute(update(AuthSession).values({column: text(f"{column} - interval '13 hours'")}))
    db.commit()
    assert people["seller"].get("/auth/me").status_code == 401


def test_changing_password_ends_the_other_sessions(people, login):
    current, other = people["seller"], login("seller@exemplo.com")
    body = {"current_password": PASSWORD, "new_password": "outra frase longa 7"}
    assert current.post("/auth/password", json=body).status_code == 204
    assert current.get("/auth/me").status_code == 200
    assert other.get("/auth/me").status_code == 401


def test_changing_password_requires_the_current_one(people):
    body = {"current_password": "errada", "new_password": "outra frase longa 7"}
    assert people["seller"].post("/auth/password", json=body).status_code == 401


def test_invite_works_only_once(client, db):
    _, token = UserService(db, get_settings()).create(
        None, name="Ana", email="ana@exemplo.com", role=Role.SELLER
    )
    body = {"token": token, "password": PASSWORD}
    assert client.post("/auth/accept-invite", json=body).status_code == 204
    assert client.post("/auth/accept-invite", json=body).status_code == 400


def test_expired_invite_is_refused(client, db):
    settings = get_settings().model_copy(update={"invite_hours": -1})
    _, token = UserService(db, settings).create(
        None, name="Ana", email="ana@exemplo.com", role=Role.SELLER
    )
    body = {"token": token, "password": PASSWORD}
    assert client.post("/auth/accept-invite", json=body).status_code == 400


@pytest.mark.parametrize("password", ["curta", "ana.lima e mais texto"])
def test_weak_passwords_are_refused(client, db, password):
    _, token = UserService(db, get_settings()).create(
        None, name="Ana", email="ana.lima@exemplo.com", role=Role.SELLER
    )
    response = client.post("/auth/accept-invite", json={"token": token, "password": password})
    assert response.status_code == 400
    assert password not in response.text


def test_requests_from_other_sites_are_refused(app, people):
    token = people["seller"].cookies["session"]
    forged = TestClient(app, cookies={"session": token})
    assert forged.post("/auth/logout").status_code == 403


def test_large_bodies_are_refused(client):
    assert client.post("/auth/login", content=b"x" * 70_000).status_code == 413
    chunks = (b"x" * 10_000 for _ in range(7))
    assert client.post("/auth/login", content=chunks).status_code == 413


def test_health_and_headers(client):
    response = client.get("/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_idle_limit_is_shorter_than_the_maximum():
    settings = get_settings()
    assert timedelta(minutes=settings.session_idle_minutes) < timedelta(
        hours=settings.session_max_hours
    )
