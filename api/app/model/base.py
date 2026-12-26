from sqlalchemy import Text
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator

from app.security import decrypt, encrypt


class Base(DeclarativeBase):
    pass


class EncryptedText(TypeDecorator[str]):
    """Texto cifrado antes de ir para o banco. Não pode ser usado em filtros SQL."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(value)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt(value)
