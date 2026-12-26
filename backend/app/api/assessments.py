import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import PagingDep, SessionDep, require
from app.domain.enums import RunStatus
from app.domain.permissions import Permission
from app.models import User
from app.repositories import access
from app.schemas.assessments import AssessmentCreate, AssessmentDetail, AssessmentOut
from app.schemas.common import Page
from app.services import assessments as service

router = APIRouter(prefix="/assessments", tags=["assessments"])

Reader = Annotated[User, Depends(require(Permission.DATASET_READ))]


@router.post("", status_code=202)
def request_assessment(
    user: Annotated[User, Depends(require(Permission.ASSESSMENT_RUN))],
    payload: AssessmentCreate,
    session: SessionDep,
) -> AssessmentOut:
    """Starts a new run. Poll GET /assessments/{id} until the status is completed or failed."""
    run = service.request_assessment(session, user, payload)
    return service.assessment_out(session, run)


@router.get("")
def list_assessments(
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    dataset_id: uuid.UUID | None = None,
    snapshot_id: uuid.UUID | None = None,
    status: RunStatus | None = None,
) -> Page[AssessmentOut]:
    """Newest first."""
    return service.list_assessments(
        session,
        user,
        dataset_id=dataset_id,
        snapshot_id=snapshot_id,
        status=status,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get("/{run_id}")
def get_assessment(user: Reader, run_id: uuid.UUID, session: SessionDep) -> AssessmentDetail:
    return service.assessment_detail(session, access.get_run(session, user, run_id))
