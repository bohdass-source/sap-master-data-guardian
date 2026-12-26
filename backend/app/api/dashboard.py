import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.assessments import DashboardOut
from app.services import dashboard as service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(
    user: Annotated[User, Depends(require(Permission.DATASET_READ))],
    session: SessionDep,
    dataset_id: uuid.UUID | None = None,
) -> DashboardOut:
    return service.dashboard(session, user, dataset_id)
