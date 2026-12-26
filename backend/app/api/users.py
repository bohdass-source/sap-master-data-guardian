import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.common import UserRef
from app.schemas.identity import UserCreate, UserOut, UserUpdate
from app.services import users as service

router = APIRouter(prefix="/users", tags=["users"])

Manager = Annotated[User, Depends(require(Permission.USER_MANAGE))]


@router.get("")
def list_users(_: Manager, session: SessionDep) -> list[UserOut]:
    return service.list_users(session)


@router.get("/directory")
def directory(_: CurrentUser, session: SessionDep) -> list[UserRef]:
    return service.directory(session)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(user: Manager, payload: UserCreate, session: SessionDep) -> UserOut:
    return service.create_user(session, user, payload)


@router.patch("/{user_id}")
def update_user(user: Manager, user_id: uuid.UUID, payload: UserUpdate, session: SessionDep) -> UserOut:
    return service.update_user(session, user, user_id, payload)
