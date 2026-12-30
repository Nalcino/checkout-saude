import uuid
from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db, set_actor
from app.gateway.evolution import Evolution
from app.gateway.google import Google
from app.gateway.meta import Meta
from app.model import Role, User
from app.model.errors import ConflictError, ForbiddenError
from app.service.auth_service import AuthService
from app.service.google_service import GoogleService
from app.service.organization_service import OrganizationService
from app.service.permissions import STAFF, sees_all_organizations

Db = Annotated[Session, Depends(get_db)]
Config = Annotated[Settings, Depends(get_settings)]


def session_token(request: Request, settings: Config) -> str | None:
    return request.cookies.get(settings.cookie_name)


@lru_cache
def _gateway() -> Evolution:
    return Evolution(get_settings())


def whatsapp_gateway(settings: Config) -> Evolution | None:
    """None quando o WhatsApp não está configurado neste servidor."""
    return _gateway() if settings.whatsapp_enabled else None


WhatsAppGateway = Annotated[Evolution | None, Depends(whatsapp_gateway)]


@lru_cache
def _meta() -> Meta:
    return Meta(get_settings())


def meta_gateway(settings: Config) -> Meta | None:
    """None quando a Meta não está configurada neste servidor."""
    return _meta() if settings.meta_enabled else None


MetaGateway = Annotated[Meta | None, Depends(meta_gateway)]


@lru_cache
def _google() -> Google:
    return Google(get_settings())


def google_gateway(settings: Config) -> Google | None:
    """None quando o Google Agenda não está configurado neste servidor."""
    return _google() if settings.google_enabled else None


GoogleGateway = Annotated[Google | None, Depends(google_gateway)]


Token = Annotated[str | None, Depends(session_token)]


def current_user(db: Db, settings: Config, token: Token) -> User:
    user = AuthService(db, settings).authenticate(token)
    # A partir daqui, o próprio banco só mostra as clínicas que esta pessoa alcança.
    set_actor(db, user.id, all_organizations=sees_all_organizations(user.role))
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require(*roles: Role) -> Callable[[User], User]:
    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise ForbiddenError("Seu perfil não permite esta ação")
        return user

    return check


Staff = Annotated[User, Depends(require(*STAFF))]

# Quem altera contatos e oportunidades. O cliente só consulta a própria clínica.
Commercial = Annotated[User, Depends(require(*STAFF, Role.OPERATOR))]


def tenant(organization_id: uuid.UUID, _user: CurrentUser, db: Db) -> uuid.UUID:
    """Confere o acesso à clínica da URL antes de qualquer rota dela."""
    return OrganizationService(db).get(organization_id).id


def active_tenant(organization_id: uuid.UUID, _user: CurrentUser, db: Db) -> uuid.UUID:
    organization = OrganizationService(db).get(organization_id)
    if not organization.active:
        raise ConflictError("A clínica está desativada")
    return organization.id


def google_service(
    organization_id: uuid.UUID, db: Db, gateway: GoogleGateway, settings: Config
) -> GoogleService:
    return GoogleService(db, organization_id, gateway, settings.public_url)


# A clínica vem da URL: a rota também precisa pedir Tenant ou ActiveTenant.
GoogleAgenda = Annotated[GoogleService, Depends(google_service)]

Tenant = Annotated[uuid.UUID, Depends(tenant)]
ActiveTenant = Annotated[uuid.UUID, Depends(active_tenant)]


# Código de um sistema externo.
BearerToken = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


ClientIp = Annotated[str, Depends(client_ip)]
