import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, PagingDep, SessionDep, require
from app.domain.enums import EntityType
from app.domain.permissions import Permission
from app.models import User
from app.schemas.common import Page
from app.schemas.datasets import CatalogEntity, DatasetAccessUpdate, DatasetDetail, DatasetOut, RecordsPage
from app.schemas.issues import ApplyCorrections, ApplyResult
from app.services import corrections
from app.services import datasets as service

router = APIRouter(tags=["datasets"])

Reader = Annotated[User, Depends(require(Permission.DATASET_READ))]
Search = Annotated[str | None, Query(max_length=100)]


@router.get("/catalog")
def catalog(_: CurrentUser) -> list[CatalogEntity]:
    return service.catalog()


@router.get("/datasets")
def list_datasets(
    user: Reader, session: SessionDep, paging: PagingDep, search: Search = None
) -> Page[DatasetOut]:
    return service.list_datasets(session, user, search=search, page=paging.page, page_size=paging.page_size)


@router.get("/datasets/{dataset_id}")
def get_dataset(user: Reader, dataset_id: uuid.UUID, session: SessionDep) -> DatasetDetail:
    return service.get_dataset(session, user, dataset_id)


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    user: Annotated[User, Depends(require(Permission.DATASET_DELETE))],
    dataset_id: uuid.UUID,
    session: SessionDep,
) -> None:
    service.delete_dataset(session, user, dataset_id)


@router.put("/datasets/{dataset_id}/access")
def update_access(
    user: Reader, dataset_id: uuid.UUID, payload: DatasetAccessUpdate, session: SessionDep
) -> DatasetDetail:
    return service.update_access(session, user, dataset_id, payload)


@router.get("/datasets/{dataset_id}/snapshots/{snapshot_id}/records")
def browse_records(
    user: Reader,
    dataset_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    entity_type: EntityType,
    session: SessionDep,
    paging: PagingDep,
    search: Search = None,
    unmask: bool = False,
) -> RecordsPage:
    return service.browse_records(
        session,
        user,
        dataset_id,
        snapshot_id,
        entity_type,
        search=search,
        unmask=unmask,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.post("/datasets/{dataset_id}/corrections/apply")
def apply_corrections(
    user: Annotated[User, Depends(require(Permission.CORRECTION_APPLY))],
    dataset_id: uuid.UUID,
    payload: ApplyCorrections,
    session: SessionDep,
) -> ApplyResult:
    return corrections.apply(session, user, dataset_id, payload)
