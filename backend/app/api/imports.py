"""Import endpoints: upload or fetch, review the staging result, commit or discard."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

from app.api.deps import PagingDep, SessionDep, SettingsDep, require
from app.core.errors import PayloadTooLargeError
from app.domain.enums import ImportSource, ImportStatus, RowStatus
from app.domain.permissions import Permission
from app.integrations.factory import describe_sources, get_adapter
from app.models import User
from app.repositories import access
from app.schemas.common import Page
from app.schemas.datasets import (
    AdapterImportRequest,
    CommitRequest,
    ImportJobOut,
    ImportSourceInfo,
    MappingUpdate,
    SourceRowOut,
)
from app.services import imports as service

router = APIRouter(prefix="/imports", tags=["imports"])

Reader = Annotated[User, Depends(require(Permission.DATASET_READ))]
Importer = Annotated[User, Depends(require(Permission.DATASET_IMPORT))]

_SOURCE_KIND = {
    "synthetic_clean": ImportSource.SYNTHETIC,
    "synthetic_corrupted": ImportSource.SYNTHETIC,
    "mock_sap": ImportSource.MOCK_SAP,
    "s4hana": ImportSource.S4HANA,
}


@router.get("/sources")
def sources(_: Reader, settings: SettingsDep) -> list[ImportSourceInfo]:
    return describe_sources(settings)


@router.post("", status_code=201)
def upload(
    user: Importer,
    session: SessionDep,
    settings: SettingsDep,
    files: Annotated[list[UploadFile], File(description="CSV, XLSX or JSON")],
    entity_types: Annotated[
        list[str] | None, Form(description="one per file, in the same order; `auto` = detect")
    ] = None,
    dataset_id: Annotated[uuid.UUID | None, Form()] = None,
    dataset_name: Annotated[str | None, Form(max_length=160)] = None,
) -> ImportJobOut:
    if len(files) > settings.max_upload_files:
        raise PayloadTooLargeError(
            f"Es sind höchstens {settings.max_upload_files} Dateien je Import erlaubt."
        )
    # One byte more than allowed is enough to notice that a file is too large.
    uploads = [
        service.Upload(f.filename or "", f.content_type, f.file.read(settings.max_upload_bytes + 1))
        for f in files
    ]
    target = service.Target(dataset_id, dataset_name)
    job = service.stage_uploads(session, user, target, uploads, entity_types or [], settings)
    return service.import_out(session, user, job)


@router.post("/from-source", status_code=201)
def import_from_source(
    payload: AdapterImportRequest, user: Importer, session: SessionDep, settings: SettingsDep
) -> ImportJobOut:
    target = service.Target(payload.dataset_id, payload.dataset_name)
    with get_adapter(payload.source, settings) as adapter:
        job = service.stage_from_adapter(session, user, target, _SOURCE_KIND[payload.source], adapter)
    return service.import_out(session, user, job)


@router.get("")
def list_imports(
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    dataset_id: uuid.UUID | None = None,
    status: ImportStatus | None = None,
) -> Page[ImportJobOut]:
    return service.list_imports(
        session, user, dataset_id=dataset_id, status=status, page=paging.page, page_size=paging.page_size
    )


@router.get("/{job_id}")
def get_import(job_id: uuid.UUID, user: Reader, session: SessionDep) -> ImportJobOut:
    return service.import_out(session, user, access.get_import(session, user, job_id))


@router.get("/{job_id}/files/{file_id}/rows")
def rows(
    job_id: uuid.UUID,
    file_id: uuid.UUID,
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    status: RowStatus | None = None,
) -> Page[SourceRowOut]:
    return service.source_rows(
        session, user, job_id, file_id, status=status, page=paging.page, page_size=paging.page_size
    )


@router.put("/{job_id}/files/{file_id}/mapping")
def update_mapping(
    job_id: uuid.UUID, file_id: uuid.UUID, payload: MappingUpdate, user: Importer, session: SessionDep
) -> ImportJobOut:
    return service.import_out(session, user, service.update_mapping(session, user, job_id, file_id, payload))


@router.post("/{job_id}/commit")
def commit(job_id: uuid.UUID, payload: CommitRequest, user: Importer, session: SessionDep) -> ImportJobOut:
    job = access.get_import(session, user, job_id)
    service.commit_import(session, user, job, payload.accept_rejected, payload.label)
    return service.import_out(session, user, job)


@router.post("/{job_id}/discard")
def discard(job_id: uuid.UUID, user: Importer, session: SessionDep) -> ImportJobOut:
    return service.import_out(session, user, service.discard_import(session, user, job_id))


@router.get("/{job_id}/errors.csv", response_class=Response)
def errors_csv(job_id: uuid.UUID, user: Reader, session: SessionDep) -> Response:
    return Response(
        service.errors_csv(session, user, job_id),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="importfehler-{job_id}.csv"'},
    )
