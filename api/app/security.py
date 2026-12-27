"""Senhas, tokens e cifragem. Nenhum outro módulo implementa criptografia."""

import hashlib
import hmac
import secrets
import uuid
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, MultiFernet

from app.config import get_settings

_hasher = PasswordHasher()  # Argon2id
# Usado quando o e-mail não existe, para o tempo de resposta não revelar isso.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> str:
    """O banco guarda só o hash dos tokens: um vazamento dele não dá acesso a contas."""
    return hashlib.sha256(value.encode()).hexdigest()


@lru_cache
def _fernet() -> MultiFernet:
    return MultiFernet([Fernet(k) for k in get_settings().key_list()])


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def search_index(organization_id: uuid.UUID, field: str, value: str) -> str:
    """Impressão digital para achar um valor cifrado por igualdade.

    Inclui a clínica: o mesmo telefone em duas clínicas gera índices diferentes, então nem quem
    lê o banco consegue cruzar os contatos delas.
    """
    message = f"{organization_id}:{field}:{value}".encode()
    key = get_settings().search_key.get_secret_value().encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()
