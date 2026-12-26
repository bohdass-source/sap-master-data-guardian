import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.assessments import ReadinessOverview
from app.services.readiness import readiness_overview

router = APIRouter(prefix="/migration", tags=["readiness"])


@router.get("/readiness")
def get_readiness(
    user: Annotated[User, Depends(require(Permission.DATASET_READ))],
    session: SessionDep,
    dataset_id: uuid.UUID,
    run_id: uuid.UUID | None = None,
) -> ReadinessOverview:
    """Result at the time of the run and the same result with today's review decisions."""
    return readiness_overview(session, user, dataset_id, run_id)
