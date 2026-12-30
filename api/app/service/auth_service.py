from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app import security
from app.config import Settings
from app.model import AuthSession, LoginFailure, User
from app.model.errors import InvalidError, TooManyAttemptsError, UnauthenticatedError
from app.repository.audit_repository import AuditRepository
from app.repository.user_repository import UserRepository

FAILURE_WINDOW = timedelta(minutes=15)
MAX_FAILURES_EMAIL_IP = 5  # alguém errando ou tentando adivinhar uma conta
MAX_FAILURES_IP = 30  # um IP testando várias contas
MAX_FAILURES_EMAIL = 50  # vários IPs contra uma conta
SEEN_INTERVAL = timedelta(minutes=1)


class AuthService:
    def __init__(self, db: Session, settings: Settings):
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.audit = AuditRepository(db)

    def login(self, email: str, password: str, ip: str) -> tuple[User, str]:
        """Devolve o usuário e o token da sessão, que só existe em claro no cookie."""
        user = self._check_password(email, password, ip)
        now = datetime.now(UTC)
        token = security.new_token()
        self.users.purge_expired(now, now - timedelta(days=1))
        self.db.add(
            AuthSession(
                token_hash=security.digest(token),
                user_id=user.id,
                created_at=now,
                last_seen_at=now,
                expires_at=now + timedelta(hours=self.settings.session_max_hours),
            )
        )
        self.audit.add("auth.login", actor_id=user.id)
        self.db.commit()
        return user, token

    def authenticate(self, token: str | None) -> User:
        error = UnauthenticatedError("Entre na sua conta para continuar")
        if not token:
            raise error
        found = self.users.session_with_user(security.digest(token))
        if not found:
            raise error
        session, user = found
        now = datetime.now(UTC)
        idle_limit = timedelta(minutes=self.settings.session_idle_minutes)
        if not user.active or now >= session.expires_at or now - session.last_seen_at > idle_limit:
            self.users.delete_session(session.token_hash)
            self.db.commit()
            raise error
        if now - session.last_seen_at > SEEN_INTERVAL:
            session.last_seen_at = now
            self.db.commit()
        return user

    def logout(self, user: User, token: str) -> None:
        self.users.delete_session(security.digest(token))
        self.audit.add("auth.logout", actor_id=user.id)
        self.db.commit()

    def change_password(self, user: User, current: str, new: str, token: str, ip: str) -> None:
        self._check_password(user.email, current, ip)
        self._set_password(user, new)
        self.users.delete_sessions_of(user.id, keep=security.digest(token))
        self.audit.add("auth.password_changed", actor_id=user.id)
        self.db.commit()

    def accept_invite(self, token: str, password: str) -> None:
        invite = self.users.invite_for_update(security.digest(token))
        user = self.users.get(invite.user_id) if invite else None
        if not invite or invite.expires_at <= datetime.now(UTC) or not user or not user.active:
            raise InvalidError("Convite inválido ou expirado. Peça um novo", "token")
        # Espera logins em andamento, para nenhum com a senha antiga escapar da limpeza.
        self.users.lock_login(security.digest(user.email))
        self._set_password(user, password)
        self.users.delete_sessions_of(user.id)
        self.audit.add("auth.invite_accepted", actor_id=user.id)
        self.db.commit()

    def _set_password(self, user: User, password: str) -> None:
        mailbox = user.email.split("@")[0]
        # Um e-mail curto, como "li@", apareceria por acaso em quase toda senha.
        if len(mailbox) >= 4 and mailbox in password.lower():
            raise InvalidError("A senha não pode conter o seu e-mail", "password")
        if security.is_guessable(password):
            raise InvalidError("Senha fácil de adivinhar. Use uma frase só sua", "password")
        user.password_hash = security.hash_password(password)
        self.users.delete_invites_of(user.id)

    def _check_password(self, email: str, password: str, ip: str) -> User:
        email = email.lower()
        email_hash = security.digest(email)
        now = datetime.now(UTC)
        since = now - FAILURE_WINDOW
        # Sempre nesta ordem. A trava do IP faz as tentativas dele passarem uma por vez:
        # sem ela, uma rajada com e-mails diferentes passaria antes de o primeiro erro ser contado.
        self.users.lock_login(email_hash)
        self.users.lock_login(f"ip:{ip}")
        if (
            self.users.count_failures(since, email_hash=email_hash, ip=ip) >= MAX_FAILURES_EMAIL_IP
            or self.users.count_failures(since, ip=ip) >= MAX_FAILURES_IP
            or self.users.count_failures(since, email_hash=email_hash) >= MAX_FAILURES_EMAIL
        ):
            raise TooManyAttemptsError("Muitas tentativas. Aguarde 15 minutos")
        user = self.users.by_email(email)
        valid = security.verify_password(user.password_hash if user else None, password)
        if not user or not valid or not user.active:
            self.db.add(LoginFailure(email_hash=email_hash, ip=ip, at=now))
            self.audit.add("auth.login_failed", actor_id=user.id if user else None)
            self.db.commit()
            # A mesma mensagem para todos os casos: não revela quais e-mails existem.
            raise UnauthenticatedError("E-mail ou senha incorretos")
        self.users.clear_failures(email_hash, ip)
        return user
