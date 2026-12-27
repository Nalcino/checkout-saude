import uuid
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.config import get_settings

_SET_ACTOR = text(
    "SELECT set_config('app.user_id', :user_id, true),"
    " set_config('app.all_organizations', :all_organizations, true),"
    " set_config('app.lead_token_hash', :lead_token_hash, true),"
    " set_config('app.organization_id', :organization_id, true)"
)


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,
        # Erros do banco não podem levar dados de pacientes para os logs.
        hide_parameters=True,
        connect_args={"connect_timeout": 5, "options": "-c statement_timeout=10000"},
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def set_actor(db: Session, user_id: uuid.UUID, *, all_organizations: bool) -> None:
    """Diz ao PostgreSQL quem está agindo, para ele filtrar as clínicas visíveis.

    Sem esta chamada, as políticas do banco não mostram nenhuma clínica.
    """
    _identify(db, user_id=str(user_id), all_organizations="on" if all_organizations else "off")


def set_integration(db: Session, token_hash: str, organization_id: uuid.UUID | None = None) -> None:
    """Como set_actor, para um sistema externo: só alcança a clínica dona do código."""
    _identify(db, lead_token_hash=token_hash, organization_id=str(organization_id or ""))


def _identify(db: Session, **values: str) -> None:
    # As quatro são sempre definidas: nada de uma identidade anterior sobra.
    empty = {
        "user_id": "",
        "all_organizations": "off",
        "lead_token_hash": "",
        "organization_id": "",
    }
    db.info["actor"] = empty | values
    if db.in_transaction():
        db.execute(_SET_ACTOR, db.info["actor"])


@event.listens_for(Session, "after_begin")
def _apply_actor(db: Session, _transaction: SessionTransaction, connection: Connection) -> None:
    # O valor vale só para a transação: não vaza para outra requisição pelo pool.
    if actor := db.info.get("actor"):
        connection.execute(_SET_ACTOR, actor)


def get_db() -> Iterator[Session]:
    with get_session_factory()() as db:
        yield db
