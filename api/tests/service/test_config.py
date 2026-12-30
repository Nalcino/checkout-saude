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


def test_meta_is_all_or_nothing_and_requires_strong_secrets():
    full = {
        "meta_app_id": "1",
        "meta_app_secret": "a" * 32,
        "meta_verify_token": "b" * 32,
        "meta_token": "c" * 32,
    }
    assert not make().meta_enabled
    assert make(**full).meta_enabled
    weak = {"meta_token": ""}, {"meta_app_secret": "curto-demais"}, {"meta_url": "http://meta"}
    for change in weak:
        with pytest.raises(ValidationError) as error:
            make(**full | change)
        assert "curto-demais" not in str(error.value)


def test_google_is_all_or_nothing_and_requires_https():
    full = {
        "google_client_id": "1",
        "google_client_secret": "segredo-do-google",
        "public_url": "https://crm.exemplo.com",
    }
    assert not make().google_enabled
    assert make(**full).google_enabled
    bad = (
        {"google_client_secret": ""},
        {"google_api_url": "http://google"},
        {"public_url": "http://crm.exemplo.com"},
        {"public_url": "https://crm.exemplo.com/"},
    )
    for change in bad:
        with pytest.raises(ValidationError) as error:
            make(**full | change)
        assert "segredo-do-google" not in str(error.value)
