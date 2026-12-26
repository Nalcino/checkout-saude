"""Testes contra um PostgreSQL real, com o mesmo usuário restrito que a API usa."""

import os
import uuid

OWNER_URL = os.environ.setdefault(
    "TEST_OWNER_URL", "postgresql+psycopg://checkout_owner:local-owner@127.0.0.1/checkout_test"
)
os.environ["MIGRATION_DATABASE_URL"] = OWNER_URL
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_APP_URL", "postgresql+psycopg://checkout_app:local-app@127.0.0.1/checkout_test"
)
os.environ["ENVIRONMENT"] = "development"
os.environ["ENCRYPTION_KEYS"] = "ZGV2LW9ubHkta2V5LWRvLW5vdC11c2UtaW4tcHJvZCE="

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import security
from app.config import get_settings
from app.database import get_session_factory
from app.main import create_app
from app.model import Base, ProfessionalProfile, Role
from app.service.auth_service import AuthService
from app.service.user_service import UserService

# Argon2id com custo mínimo: o custo real deixaria a suíte lenta.
security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
security._DUMMY_HASH = security._hasher.hash("x")

PASSWORD = "uma frase longa 42"
HEADERS = {"X-Requested-With": "checkout"}


@pytest.fixture(scope="session")
def owner_engine():
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(OWNER_URL)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(request):
    if "db" not in request.fixturenames and "client" not in request.fixturenames:
        return
    engine = request.getfixturevalue("owner_engine")
    tables = ", ".join(Base.metadata.tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def db(clean_database):
    with get_session_factory()() as session:
        yield session


@pytest.fixture(scope="session")
def app():
    return create_app()


@pytest.fixture
def client(app, clean_database):
    return TestClient(app, headers=HEADERS)


@pytest.fixture
def make_user(db):
    """Cria a conta pelo mesmo caminho da produção: convite e aceite."""

    def make(email: str, role: Role, seller=None):
        profile = None
        if seller:
            profile = ProfessionalProfile(
                seller_id=seller.id,
                specialty="Odontologia",
                commission_bps=500,
                platform_fee_bps=200,
            )
        user, token = UserService(db, get_settings()).create(
            None, name=email.split("@")[0], email=email, role=role, profile=profile
        )
        AuthService(db, get_settings()).accept_invite(token, PASSWORD)
        return user

    return make


@pytest.fixture
def login(app):
    def do(email: str) -> TestClient:
        client = TestClient(app, headers=HEADERS)
        response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
        assert response.status_code == 200, response.text
        return client

    return do


@pytest.fixture
def people(make_user, login):
    """Um profissional e um seller vinculados, mais outro par sem relação com eles."""
    seller = make_user("seller@exemplo.com", Role.SELLER)
    other_seller = make_user("vendas2@exemplo.com", Role.SELLER)
    make_user("helena@exemplo.com", Role.PROFESSIONAL, seller)
    make_user("caio@exemplo.com", Role.PROFESSIONAL, other_seller)
    make_user("gestora@exemplo.com", Role.ADMIN)
    return {
        "professional": login("helena@exemplo.com"),
        "seller": login("seller@exemplo.com"),
        "other_professional": login("caio@exemplo.com"),
        "other_seller": login("vendas2@exemplo.com"),
        "admin": login("gestora@exemplo.com"),
    }


@pytest.fixture
def charge_body():
    def make(**changes):
        return {
            "request_id": str(uuid.uuid4()),
            "patient_name": "Marina Lopes",
            "patient_phone": "+55 (11) 5555-0142",
            "patient_email": "marina@exemplo.com",
            "patient_consent": True,
            "procedure": "Implante dentário",
            "included": ["Implante", "Coroa"],
            "amount_cents": 1_000_000,
            "max_discount_bps": 1000,
            "max_installments": 12,
            "card_fee_payer": "patient",
        } | changes

    return make
