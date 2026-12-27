from fastapi import APIRouter, Response

from app.controller.deps import ClientIp, Config, CurrentUser, Db, Token
from app.controller.schemas import AcceptInviteIn, LoginIn, PasswordIn, UserOut
from app.database import set_actor
from app.service.auth_service import AuthService
from app.service.permissions import sees_all_organizations

router = APIRouter(prefix="/auth", tags=["Autenticação"])


@router.post("/login")
def login(body: LoginIn, response: Response, db: Db, settings: Config, ip: ClientIp) -> UserOut:
    user, token = AuthService(db, settings).login(body.email, body.password.get_secret_value(), ip)
    set_actor(db, user.id, all_organizations=sees_all_organizations(user.role))
    response.set_cookie(
        settings.cookie_name,
        token,
        max_age=settings.session_max_hours * 3600,
        path="/",
        httponly=True,  # JavaScript não lê o token
        secure=settings.is_production,
        samesite="strict",
    )
    return UserOut.model_validate(user)


@router.post("/logout", status_code=204)
def logout(user: CurrentUser, token: Token, response: Response, db: Db, settings: Config) -> None:
    AuthService(db, settings).logout(user, token or "")
    response.delete_cookie(
        settings.cookie_name,
        path="/",
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
    )


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/password", status_code=204)
def change_password(
    body: PasswordIn, user: CurrentUser, token: Token, db: Db, settings: Config, ip: ClientIp
) -> None:
    AuthService(db, settings).change_password(
        user,
        body.current_password.get_secret_value(),
        body.new_password.get_secret_value(),
        token or "",
        ip,
    )


@router.post("/accept-invite", status_code=204)
def accept_invite(body: AcceptInviteIn, db: Db, settings: Config) -> None:
    AuthService(db, settings).accept_invite(
        body.token.get_secret_value(), body.password.get_secret_value()
    )
