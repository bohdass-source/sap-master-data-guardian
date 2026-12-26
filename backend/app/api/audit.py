import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import PagingDep, SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.common import Page, TimelineEntry
from app.services import audit_queries as service

router = APIRouter(prefix="/audit", tags=["audit"])

_Name = Annotated[str | None, Query(max_length=60, pattern=r"^[a-z_.]+$")]


@router.get("")
def list_events(
    _: Annotated[User, Depends(require(Permission.AUDIT_READ))],
    session: SessionDep,
    paging: PagingDep,
    dataset_id: uuid.UUID | None = None,
    action: _Name = None,
    object_type: _Name = None,
) -> Page[TimelineEntry]:
    return service.list_events(
        session,
        dataset_id=dataset_id,
        action=action,
        object_type=object_type,
        page=paging.page,
        page_size=paging.page_size,
    )
