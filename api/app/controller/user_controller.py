import uuid

from fastapi import APIRouter

from app.controller.deps import Config, Db, Staff
from app.controller.schemas import (
    ActiveIn,
    InviteOut,
    OrganizationIdsIn,
    UserCreatedOut,
    UserIn,
    UserOut,
)
from app.service.user_service import UserService

router = APIRouter(prefix="/users", tags=["Usuários"])


@router.get("")
def list_users(actor: Staff, db: Db, settings: Config) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in UserService(db, settings).list(actor)]


@router.post("", status_code=201)
def create_user(body: UserIn, actor: Staff, db: Db, settings: Config) -> UserCreatedOut:
    user, token = UserService(db, settings).create(
        actor,
        name=body.name,
        email=body.email,
        role=body.role,
        organization_ids=body.organization_ids,
    )
    return UserCreatedOut(
        user=UserOut.model_validate(user), invite_token=token, valid_hours=settings.invite_hours
    )


@router.put("/{user_id}/organizations")
def set_user_organizations(
    user_id: uuid.UUID, body: OrganizationIdsIn, actor: Staff, db: Db, settings: Config
) -> UserOut:
    user = UserService(db, settings).set_organizations(actor, user_id, body.organization_ids)
    return UserOut.model_validate(user)


@router.post("/{user_id}/invite", status_code=201)
def invite_user(user_id: uuid.UUID, actor: Staff, db: Db, settings: Config) -> InviteOut:
    token = UserService(db, settings).invite(actor, user_id)
    return InviteOut(invite_token=token, valid_hours=settings.invite_hours)


@router.put("/{user_id}/active")
def set_user_active(
    user_id: uuid.UUID, body: ActiveIn, actor: Staff, db: Db, settings: Config
) -> UserOut:
    return UserOut.model_validate(UserService(db, settings).set_active(actor, user_id, body.active))
