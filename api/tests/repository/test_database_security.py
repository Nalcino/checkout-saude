import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import get_session_factory, set_actor
from app.model import User


def visible(db) -> set[str]:
    # De propósito, sem filtro nenhum: simula um programador que esqueceu o WHERE.
    return set(db.scalars(text("SELECT name FROM organizations")))


def user_id(db, email):
    return db.scalar(select(User.id).where(User.email == email))


def test_without_an_actor_nothing_is_visible(world):
    with get_session_factory()() as db:
        assert visible(db) == set()
        assert db.scalar(text("SELECT count(*) FROM memberships")) == 0


def test_a_query_without_filter_only_returns_the_users_organizations(world):
    with get_session_factory()() as db:
        set_actor(db, user_id(db, "cliente@exemplo.com"), all_organizations=False)
        assert visible(db) == {"Sorriso"}
        db.commit()  # a transação seguinte continua com o mesmo filtro
        assert visible(db) == {"Sorriso"}
        set_actor(db, user_id(db, "ambas@exemplo.com"), all_organizations=False)
        assert visible(db) == {"Sorriso", "Pele"}


def test_the_actor_does_not_leak_to_the_next_request(world):
    # Pool de uma conexão só, para as duas sessões usarem a mesma.
    url = get_settings().database_url.get_secret_value()
    factory = sessionmaker(create_engine(url, pool_size=1, max_overflow=0))
    with factory() as db:
        set_actor(db, user_id(db, "gestora@exemplo.com"), all_organizations=True)
        assert len(visible(db)) == 2
        backend = db.scalar(text("SELECT pg_backend_pid()"))
        db.commit()
    with factory() as db:
        assert db.scalar(text("SELECT pg_backend_pid()")) == backend  # a mesma conexão
        assert visible(db) == set()


def test_the_database_refuses_self_granted_access(world):
    with get_session_factory()() as db:
        me = user_id(db, "cliente@exemplo.com")
        set_actor(db, me, all_organizations=False)
        with pytest.raises(ProgrammingError, match="row-level security"):
            db.execute(
                text("INSERT INTO memberships VALUES (:me, :other)"),
                {"me": me, "other": world.pele.id},
            )
        db.rollback()
        changed = db.execute(text("UPDATE organizations SET name = 'invadida'"))
        assert changed.rowcount == 0


def test_every_table_with_organization_data_has_row_level_security(owner_engine):
    """Falha se uma tabela nova tiver organization_id e esquecer a política."""
    query = text(
        "SELECT c.relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
        " WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace"
        " AND a.attname = 'organization_id' AND NOT a.attisdropped"
        " AND (NOT c.relrowsecurity OR NOT EXISTS"
        " (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid))"
    )
    with owner_engine.connect() as connection:
        assert connection.scalars(query).all() == []


def test_tokens_and_passwords_are_never_stored_in_clear(world, db):
    cookie = world.operator.cookies["session"]
    assert cookie not in str(db.execute(text("SELECT * FROM sessions")).all())
    hashes = db.scalars(text("SELECT password_hash FROM users")).all()
    assert all(value.startswith("$argon2id$") for value in hashes)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET action = 'x'",
        "DELETE FROM audit_logs",
        "DELETE FROM organizations",
        "DELETE FROM users",
        "DROP TABLE audit_logs",
        "CREATE TABLE intruder (id int)",
        "ALTER TABLE organizations DISABLE ROW LEVEL SECURITY",
    ],
)
def test_api_database_user_has_minimum_privileges(db, statement):
    with pytest.raises(ProgrammingError):
        db.execute(text(statement))


def test_migration_matches_the_models(owner_engine):
    command.check(Config("alembic.ini"))


def test_names_are_unique_ignoring_case(make_organization):
    make_organization("Sorriso")
    with pytest.raises(IntegrityError):
        make_organization("SORRISO")


def test_client_sees_nothing_of_a_deactivated_organization(world, db):
    assert world.manager.put(
        f"/organizations/{world.sorriso.id}/active", json={"active": False}
    ).is_success
    set_actor(db, user_id(db, "cliente@exemplo.com"), all_organizations=False)
    assert visible(db) == set()
