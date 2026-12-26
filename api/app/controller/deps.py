from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.model import Role, User
from app.model.errors import ForbiddenError
from app.service.auth_service import AuthService

Db = Annotated[Session, Depends(get_db)]
Config = Annotated[Settings, Depends(get_settings)]


def session_token(request: Request, settings: Config) -> str | None:
    return request.cookies.get(settings.cookie_name)


Token = Annotated[str | None, Depends(session_token)]


def current_user(db: Db, settings: Config, token: Token) -> User:
    return AuthService(db, settings).authenticate(token)


CurrentUser = Annotated[User, Depends(current_user)]


def require(*roles: Role) -> Callable[[User], User]:
    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise ForbiddenError("Seu perfil não permite esta ação")
        return user

    return check


Admin = Annotated[User, Depends(require(Role.ADMIN))]
Professional = Annotated[User, Depends(require(Role.PROFESSIONAL))]
Seller = Annotated[User, Depends(require(Role.SELLER))]
Participant = Annotated[User, Depends(require(Role.PROFESSIONAL, Role.SELLER))]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


ClientIp = Annotated[str, Depends(client_ip)]
