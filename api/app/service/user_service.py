import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.config import Settings
from app.model import Invite, Organization, Role, User
from app.model.errors import ConflictError, ForbiddenError, InvalidError, NotFoundError
from app.repository.audit_repository import AuditRepository
from app.repository.organization_repository import OrganizationRepository
from app.repository.user_repository import UserRepository
from app.service.permissions import manageable_roles, organizations_error


class UserService:
    """Contas são criadas só pela equipe de gestão. Não existe cadastro aberto."""

    def __init__(self, db: Session, settings: Settings):
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.organizations = OrganizationRepository(db)
        self.audit = AuditRepository(db)

    def list(self, actor: User) -> list[User]:
        return self.users.list_with_roles(manageable_roles(actor.role))

    def create_first_superadmin(self, *, name: str, email: str) -> tuple[User, str]:
        """Usado só pela linha de comando, quando ainda não há quem crie contas."""
        return self._create(None, name, email, Role.SUPERADMIN, [])

    def create(
        self, actor: User, *, name: str, email: str, role: Role, organization_ids: set[uuid.UUID]
    ) -> tuple[User, str]:
        """Cria a conta sem senha e devolve o convite, exibido uma única vez."""
        if role not in manageable_roles(actor.role):
            raise ForbiddenError("Seu perfil não pode criar este tipo de conta")
        return self._create(actor, name, email, role, self._organizations(role, organization_ids))

    def set_organizations(
        self, actor: User, user_id: uuid.UUID, organization_ids: set[uuid.UUID]
    ) -> User:
        user = self._get(actor, user_id)
        user.organizations = self._organizations(user.role, organization_ids)
        self.audit.add(
            "user.organizations_set",
            actor_id=actor.id,
            target_id=user.id,
            detail=f"{len(organization_ids)} clínicas",
        )
        self.db.commit()
        return user

    def invite(self, actor: User, user_id: uuid.UUID) -> str:
        """Novo convite: serve também para redefinir a senha. A atual vale até o aceite."""
        user = self._get(actor, user_id)
        if not user.active:
            raise ConflictError("A conta está desativada")
        token = self._new_invite(user)
        self.audit.add("user.invited", actor_id=actor.id, target_id=user.id)
        self.db.commit()
        return token

    def set_active(self, actor: User, user_id: uuid.UUID, active: bool) -> User:
        user = self._get(actor, user_id)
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

    def _create(
        self,
        actor: User | None,
        name: str,
        email: str,
        role: Role,
        organizations: "list[Organization]",
    ) -> tuple[User, str]:
        user = User(
            id=uuid.uuid4(),
            name=name,
            email=email.lower(),
            role=role,
            active=True,
            organizations=organizations,
        )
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

    def _get(self, actor: User, user_id: uuid.UUID) -> User:
        # Filtra pelo perfil: um gestor não pode, por exemplo, convidar (e trocar a senha de)
        # um superadministrador. Responde como se a conta não existisse.
        user = self.users.get_for_update(user_id, manageable_roles(actor.role))
        if not user:
            raise NotFoundError("Conta não encontrada")
        return user

    def _organizations(self, role: str, ids: set[uuid.UUID]) -> "list[Organization]":
        if message := organizations_error(role, len(ids)):
            raise InvalidError(message, "organization_ids")
        found = self.organizations.get_many(ids) if ids else []
        if len(found) != len(ids):
            raise InvalidError("Clínica não encontrada", "organization_ids")
        return found

    def _new_invite(self, user: User) -> str:
        self.users.delete_invites_of(user.id)
        token = security.new_token()
        expires_at = datetime.now(UTC) + timedelta(hours=self.settings.invite_hours)
        self.db.add(
            Invite(token_hash=security.digest(token), user_id=user.id, expires_at=expires_at)
        )
        return token
