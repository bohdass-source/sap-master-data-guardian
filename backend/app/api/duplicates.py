import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import PagingDep, SessionDep, require
from app.domain.enums import DuplicateStatus, EntityType
from app.domain.permissions import Permission
from app.models import User
from app.schemas.common import Page, SortOrder
from app.schemas.issues import DuplicateDetail, DuplicateOut, DuplicateReview
from app.services import duplicates as service

router = APIRouter(prefix="/duplicates", tags=["duplicates"])

Reader = Annotated[User, Depends(require(Permission.DATASET_READ))]


@router.get("")
def list_duplicates(
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    dataset_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    status: DuplicateStatus | None = None,
    entity_type: EntityType | None = None,
    min_score: Annotated[float | None, Query(ge=0, le=100, allow_inf_nan=False)] = None,
    sort: service.DuplicateSort = "score",
    order: SortOrder = "desc",
) -> Page[DuplicateOut]:
    """Without `run_id`: candidates of the latest completed run of the data set (or of each visible one)."""
    return service.list_duplicates(
        session,
        user,
        dataset_id=dataset_id,
        run_id=run_id,
        status=status,
        entity_type=entity_type,
        min_score=min_score,
        sort=sort,
        order=order,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get("/{candidate_id}")
def get_duplicate(user: Reader, candidate_id: uuid.UUID, session: SessionDep) -> DuplicateDetail:
    return service.get_duplicate(session, user, candidate_id)


@router.post("/{candidate_id}/review")
def review_duplicate(
    user: Annotated[User, Depends(require(Permission.DUPLICATE_REVIEW))],
    candidate_id: uuid.UUID,
    payload: DuplicateReview,
    session: SessionDep,
) -> DuplicateDetail:
    return service.review(session, user, candidate_id, payload)
