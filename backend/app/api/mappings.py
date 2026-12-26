import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.reports import MappingProfileOut, MappingProfileUpdate
from app.services import mappings as service

router = APIRouter(prefix="/migration/mappings", tags=["mappings"])

Reader = Annotated[User, Depends(require(Permission.DATASET_READ))]
Editor = Annotated[User, Depends(require(Permission.MAPPING_EDIT))]


@router.get("")
def list_mappings(user: Reader, session: SessionDep) -> list[MappingProfileOut]:
    return service.list_profiles(session)


@router.get("/{profile_id}")
def get_mapping(profile_id: uuid.UUID, user: Reader, session: SessionDep) -> MappingProfileOut:
    return service.to_out(service.get_profile(session, profile_id))


@router.patch("/{profile_id}")
def update_mapping(
    profile_id: uuid.UUID, payload: MappingProfileUpdate, user: Editor, session: SessionDep
) -> MappingProfileOut:
    return service.update_profile(session, user, profile_id, payload)
