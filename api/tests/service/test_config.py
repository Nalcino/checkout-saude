import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import DEV_ENCRYPTION_KEY, DEV_SEARCH_KEY, Settings


def make(**changes):
    return Settings(
        **{
            "environment": "production",
            "database_url": "postgresql+psycopg://u:segredo@h/d",
            "encryption_keys": Fernet.generate_key().decode(),
            "search_key": "x" * 32,
        }
        | changes
    )


def test_production_uses_host_cookie():
    assert make().cookie_name == "__Host-session"


@pytest.mark.parametrize("key", [DEV_ENCRYPTION_KEY, "", "chave-ruim-secreta"])
def test_production_refuses_bad_keys_without_printing_secrets(key):
    with pytest.raises(ValidationError) as error:
        make(encryption_keys=key)
    assert "segredo" not in str(error.value)
    assert "chave-ruim-secreta" not in str(error.value)


@pytest.mark.parametrize("key", [DEV_SEARCH_KEY, "curta"])
def test_production_refuses_a_weak_search_key(key):
    with pytest.raises(ValidationError) as error:
        make(search_key=key)
    assert key not in str(error.value)
