import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError


def test_patient_data_is_encrypted_at_rest(people, charge_body, db):
    assert people["professional"].post("/charges", json=charge_body()).status_code == 201
    row = db.execute(text("SELECT * FROM charges")).mappings().one()
    stored = " ".join(str(value) for value in row.values())
    for secret in ["Marina", "5555", "marina@", "Implante", "Coroa"]:
        assert secret not in stored


def test_tokens_and_passwords_are_never_stored_in_clear(people, db):
    cookie = people["seller"].cookies["session"]
    assert cookie not in str(db.execute(text("SELECT * FROM sessions")).all())
    hashes = db.scalars(text("SELECT password_hash FROM users")).all()
    assert all(value.startswith("$argon2id$") for value in hashes)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET action = 'x'",
        "DELETE FROM audit_logs",
        "DELETE FROM charges",
        "DELETE FROM users",
        "DROP TABLE audit_logs",
        "CREATE TABLE intruder (id int)",
    ],
)
def test_api_database_user_has_minimum_privileges(db, statement):
    with pytest.raises(ProgrammingError):
        db.execute(text(statement))


def test_migration_matches_the_models(owner_engine):
    from alembic import command
    from alembic.config import Config

    command.check(Config("alembic.ini"))
