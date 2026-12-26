import uuid

from fastapi import APIRouter

from app.controller.deps import Admin, Config, Db
from app.controller.schemas import ActiveIn, InviteOut, UserCreatedOut, UserIn, UserOut
from app.model import ProfessionalProfile
from app.repository.user_repository import UserRepository
from app.service.user_service import UserService

router = APIRouter(prefix="/admin/users", tags=["Administração"])


@router.get("")
def list_users(_admin: Admin, db: Db) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in UserRepository(db).list_all()]


@router.post("", status_code=201)
def create_user(body: UserIn, admin: Admin, db: Db, settings: Config) -> UserCreatedOut:
    profile = ProfessionalProfile(**body.professional.model_dump()) if body.professional else None
    user, token = UserService(db, settings).create(
        admin, name=body.name, email=body.email, role=body.role, profile=profile
    )
    return UserCreatedOut(user=UserOut.model_validate(user), invite_token=token)


@router.post("/{user_id}/invite", status_code=201)
def invite_user(user_id: uuid.UUID, admin: Admin, db: Db, settings: Config) -> InviteOut:
    return InviteOut(invite_token=UserService(db, settings).invite(admin, user_id))


@router.put("/{user_id}/active")
def set_active(
    user_id: uuid.UUID, body: ActiveIn, admin: Admin, db: Db, settings: Config
) -> UserOut:
    return UserOut.model_validate(UserService(db, settings).set_active(admin, user_id, body.active))
