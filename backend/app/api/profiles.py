import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.profiles import ProfileCreate, ProfileOut, ProfileUpdate
from app.services import profiles as service

router = APIRouter(prefix="/profiles", tags=["profiles"])

Editor = Annotated[User, Depends(require(Permission.PROFILE_EDIT))]


@router.get("")
def list_profiles(_: CurrentUser, session: SessionDep) -> list[ProfileOut]:
    return service.list_profiles(session)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_profile(user: Editor, payload: ProfileCreate, session: SessionDep) -> ProfileOut:
    return service.create_profile(session, user, payload)


@router.patch("/{profile_id}")
def update_profile(
    user: Editor, profile_id: uuid.UUID, payload: ProfileUpdate, session: SessionDep
) -> ProfileOut:
    return service.update_profile(session, user, profile_id, payload)
