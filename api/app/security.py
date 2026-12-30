"""Senhas, tokens e cifragem. Nenhum outro módulo implementa criptografia."""

import hashlib
import hmac
import re
import secrets
import threading
import uuid
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, MultiFernet

from app.config import get_settings

_hasher = PasswordHasher()  # Argon2id
# Usado quando o e-mail não existe, para o tempo de resposta não revelar isso.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))
# Cada cálculo ocupa 64 MB. Sem este teto, uma rajada de logins esgota a memória e derruba a API.
_hashing = threading.Semaphore(3)

_COMMON_WORDS = re.compile(
    "senha|password|pass|administrador|admin|mudar|trocar|teste|test|clinica|clínica|saude|saúde"
    "|health|anx|crm|brasil|bemvindo|acesso|usuario|usuário|login|gestor|operador|cliente"
)
_SEQUENCES = ("abcdefghijklmnopqrstuvwxyz", "qwertyuiopasdfghjklzxcvbnm", "1q2w3e4r5t6y7u8i9o0p")


def is_guessable(password: str) -> bool:
    """Senhas longas que um atacante testa primeiro, como "Senha@123456" e "qwertyuiopas"."""
    text = password.lower()
    if len(set(text)) < 6 or any(text in s or text in s[::-1] for s in _SEQUENCES):
        return True
    # Sem as palavras comuns, os números e os símbolos, precisa sobrar alguma coisa.
    return len(re.sub(r"[\W\d_]", "", _COMMON_WORDS.sub("", text))) < 4


def hash_password(password: str) -> str:
    with _hashing:
        return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        with _hashing:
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


def page_code(page_id: str) -> str:
    """Código interno de uma página do Facebook. O número dela é público, e este não pode ser."""
    key = get_settings().search_key.get_secret_value().encode()
    return hmac.new(key, f"facebook-page:{page_id}".encode(), hashlib.sha256).hexdigest()


def search_index(organization_id: uuid.UUID, field: str, value: str) -> str:
    """Impressão digital para achar um valor cifrado por igualdade.

    Inclui a clínica: o mesmo telefone em duas clínicas gera índices diferentes, então nem quem
    lê o banco consegue cruzar os contatos delas.
    """
    message = f"{organization_id}:{field}:{value}".encode()
    key = get_settings().search_key.get_secret_value().encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()
