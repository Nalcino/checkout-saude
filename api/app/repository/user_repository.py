import uuid
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.model import AuthSession, Invite, LoginFailure, User


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def by_email(self, email: str) -> User | None:
        # Relê do banco: a senha pode ter mudado enquanto se esperava o lock_login.
        query = select(User).where(User.email == email).execution_options(populate_existing=True)
        return self.db.scalar(query)

    def list_all(self) -> list[User]:
        return list(self.db.scalars(select(User).order_by(User.name, User.id)))

    # Sessões

    def session_with_user(self, token_hash: str) -> tuple[AuthSession, User] | None:
        row = self.db.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_hash == token_hash)
        ).first()
        return (row[0], row[1]) if row else None

    def delete_session(self, token_hash: str) -> None:
        self.db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash))

    def delete_sessions_of(self, user_id: uuid.UUID, keep: str | None = None) -> None:
        query = delete(AuthSession).where(AuthSession.user_id == user_id)
        if keep:
            query = query.where(AuthSession.token_hash != keep)
        self.db.execute(query)

    # Convites

    def invite_for_update(self, token_hash: str) -> Invite | None:
        return self.db.scalar(
            select(Invite).where(Invite.token_hash == token_hash).with_for_update()
        )

    def delete_invites_of(self, user_id: uuid.UUID) -> None:
        self.db.execute(delete(Invite).where(Invite.user_id == user_id))

    # Tentativas de login

    def lock_login(self, email_hash: str) -> None:
        """Enfileira tentativas simultâneas no mesmo e-mail, para não furarem o limite."""
        self.db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(email_hash, 0))))

    def count_failures(
        self, since: datetime, *, email_hash: str | None = None, ip: str | None = None
    ) -> int:
        query = select(func.count()).select_from(LoginFailure).where(LoginFailure.at > since)
        if email_hash is not None:
            query = query.where(LoginFailure.email_hash == email_hash)
        if ip is not None:
            query = query.where(LoginFailure.ip == ip)
        return self.db.scalar(query) or 0

    def clear_failures(self, email_hash: str, ip: str) -> None:
        self.db.execute(
            delete(LoginFailure).where(LoginFailure.email_hash == email_hash, LoginFailure.ip == ip)
        )

    def purge_expired(self, now: datetime, failures_before: datetime) -> None:
        self.db.execute(delete(AuthSession).where(AuthSession.expires_at < now))
        self.db.execute(delete(LoginFailure).where(LoginFailure.at < failures_before))
