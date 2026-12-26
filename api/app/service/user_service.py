import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.config import Settings
from app.model import Invite, ProfessionalProfile, Role, User
from app.model.errors import ConflictError, InvalidError, NotFoundError
from app.repository.audit_repository import AuditRepository
from app.repository.user_repository import UserRepository


class UserService:
    """Contas são criadas só pelo administrador. Não existe cadastro aberto."""

    def __init__(self, db: Session, settings: Settings):
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.audit = AuditRepository(db)

    def create(
        self,
        actor: User | None,
        *,
        name: str,
        email: str,
        role: Role,
        profile: ProfessionalProfile | None = None,
    ) -> tuple[User, str]:
        """Cria a conta sem senha e devolve o convite, exibido uma única vez."""
        if (role == Role.PROFESSIONAL) != (profile is not None):
            raise InvalidError("Os dados comerciais são só para profissionais", "professional")
        if profile:
            seller = self.users.get(profile.seller_id)
            if not seller or seller.role != Role.SELLER or not seller.active:
                raise InvalidError("Informe um seller ativo", "professional.seller_id")
        user = User(id=uuid.uuid4(), name=name, email=email.lower(), role=role, profile=profile)
        self.db.add(user)
        try:
            self.db.flush()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Já existe uma conta com este e-mail", "email") from error
        token = self._new_invite(user)
        self.audit.add("user.created", actor_id=actor.id if actor else None, target_id=user.id)
        self.db.commit()
        return user, token

    def invite(self, actor: User, user_id: uuid.UUID) -> str:
        """Novo convite: serve também para redefinir a senha. A atual vale até o aceite."""
        user = self._get(user_id)
        if not user.active:
            raise ConflictError("A conta está desativada")
        token = self._new_invite(user)
        self.audit.add("user.invited", actor_id=actor.id, target_id=user.id)
        self.db.commit()
        return token

    def set_active(self, actor: User, user_id: uuid.UUID, active: bool) -> User:
        user = self._get(user_id)
        if user.id == actor.id:
            raise ConflictError("Você não pode desativar a própria conta")
        user.active = active
        if not active:
            self.users.delete_sessions_of(user.id)
            self.users.delete_invites_of(user.id)
        action = "user.activated" if active else "user.deactivated"
        self.audit.add(action, actor_id=actor.id, target_id=user.id)
        self.db.commit()
        return user

    def _get(self, user_id: uuid.UUID) -> User:
        user = self.users.get(user_id)
        if not user:
            raise NotFoundError("Conta não encontrada")
        return user

    def _new_invite(self, user: User) -> str:
        self.users.delete_invites_of(user.id)
        token = security.new_token()
        expires_at = datetime.now(UTC) + timedelta(hours=self.settings.invite_hours)
        self.db.add(
            Invite(token_hash=security.digest(token), user_id=user.id, expires_at=expires_at)
        )
        return token
