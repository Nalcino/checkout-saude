"""Testes contra um PostgreSQL real, com o mesmo usuário restrito que a API usa."""

import os
import uuid
from dataclasses import dataclass

OWNER_URL = os.environ.setdefault(
    "TEST_OWNER_URL", "postgresql+psycopg://checkout_owner:local-owner@127.0.0.1/checkout_test"
)
os.environ["MIGRATION_DATABASE_URL"] = OWNER_URL
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_APP_URL", "postgresql+psycopg://checkout_app:local-app@127.0.0.1/checkout_test"
)
os.environ["ENVIRONMENT"] = "development"
os.environ["SEARCH_KEY"] = "chave-de-busca-so-para-desenvolvimento"
os.environ["ENCRYPTION_KEYS"] = "ZGV2LW9ubHkta2V5LWRvLW5vdC11c2UtaW4tcHJvZCE="

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from app import security
from app.config import get_settings
from app.database import get_session_factory, set_actor
from app.main import create_app
from app.model import Base, Organization, Role, User
from app.service.auth_service import AuthService
from app.service.pipeline_service import PipelineService
from app.service.user_service import UserService

# Argon2id com custo mínimo: o custo real deixaria a suíte lenta.
security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
security._DUMMY_HASH = security._hasher.hash("x")

PASSWORD = "uma frase longa 42"
HEADERS = {"X-Requested-With": "checkout"}


def as_staff(db) -> None:
    set_actor(db, uuid.uuid4(), all_organizations=True)


@pytest.fixture(scope="session")
def owner_engine():
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(OWNER_URL)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(request):
    if not {"db", "client"} & set(request.fixturenames):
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
def make_organization(db):
    def make(name: str) -> Organization:
        organization = Organization(name=name, active=True)
        as_staff(db)
        db.add(organization)
        db.flush()
        PipelineService(db, organization.id).add_defaults()
        db.commit()
        return organization

    return make


@pytest.fixture
def make_user(db):
    """Cria a conta pelo mesmo caminho da produção: convite e aceite."""

    def make(email: str, role: Role, *organizations: Organization) -> User:
        as_staff(db)
        service = UserService(db, get_settings())
        # A auditoria exige um autor real; o primeiro é criado como na linha de comando.
        root = db.scalar(select(User).where(User.email == "raiz@exemplo.com"))
        if root is None:
            root, token = service.create_first_superadmin(name="raiz", email="raiz@exemplo.com")
            AuthService(db, get_settings()).accept_invite(token, PASSWORD)
        user, token = service.create(
            root,
            name=email.split("@")[0],
            email=email,
            role=role,
            organization_ids={o.id for o in organizations},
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


@dataclass
class World:
    """Duas clínicas sem relação, cada uma com seu cliente e seu operador."""

    sorriso: Organization
    pele: Organization
    superadmin: TestClient
    manager: TestClient
    operator: TestClient  # só Sorriso
    both_operator: TestClient  # Sorriso e Pele
    client: TestClient  # só Sorriso
    other_client: TestClient  # só Pele


@pytest.fixture
def world(make_organization, make_user, login) -> World:
    sorriso, pele = make_organization("Sorriso"), make_organization("Pele")
    make_user("gestora@exemplo.com", Role.MANAGER)
    make_user("operador@exemplo.com", Role.OPERATOR, sorriso)
    make_user("ambas@exemplo.com", Role.OPERATOR, sorriso, pele)
    make_user("cliente@exemplo.com", Role.CLIENT, sorriso)
    make_user("outro@exemplo.com", Role.CLIENT, pele)
    return World(
        sorriso,
        pele,
        login("raiz@exemplo.com"),
        login("gestora@exemplo.com"),
        login("operador@exemplo.com"),
        login("ambas@exemplo.com"),
        login("cliente@exemplo.com"),
        login("outro@exemplo.com"),
    )
