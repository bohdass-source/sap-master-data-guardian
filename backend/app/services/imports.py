"""Import pipeline: stage -> check mapping -> commit as a new snapshot (or discard).

Staging keeps every delivered row unchanged in `source_records` together with its verdict. The
normalised values are not stored twice; they are derived again from the raw row and the mapping
whenever they are needed, so staging and commit cannot disagree.
"""

import csv
import hashlib
import io
import json
import uuid
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, delete, func, insert, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    PayloadTooLargeError,
    ValidationFailedError,
)
from app.domain.catalog import CATALOG, pii_fields
from app.domain.enums import EntityType, ImportSource, ImportStatus, RowStatus, SnapshotKind
from app.domain.masking import mask_value, visible_record
from app.domain.permissions import Permission, has_permission
from app.integrations.base import SAPDataSourceAdapter
from app.models import Dataset, DatasetSnapshot, ImportFile, ImportJob, SourceRecord, User
from app.repositories import access
from app.repositories.snapshots import create_snapshot, latest_snapshot
from app.schemas.common import Page
from app.schemas.datasets import ImportFileOut, ImportJobOut, MappingUpdate, SourceRowOut
from app.services import audit, staging
from app.services.csv_safety import escape_cell
from app.services.file_parsing import CellBudget, ParsedRow, ParsedTable, parse_file
from app.services.refs import user_refs

AUTO = "auto"
_ADAPTER_FORMAT = "adapter"
_FICTIONAL_SOURCES = frozenset({ImportSource.SYNTHETIC, ImportSource.MOCK_SAP})
_OPEN_STATES = frozenset({ImportStatus.STAGED, ImportStatus.INVALID})


@dataclass(frozen=True, slots=True)
class Upload:
    filename: str
    content_type: str | None
    data: bytes


@dataclass(frozen=True, slots=True)
class Target:
    """Existing data set or the name of a new one; exactly one of them is set."""

    dataset_id: uuid.UUID | None
    dataset_name: str | None


# --- staging ------------------------------------------------------------------------------


def stage_uploads(
    session: Session,
    user: User,
    target: Target,
    uploads: Sequence[Upload],
    entity_types: Sequence[str],
    settings: Settings,
) -> ImportJob:
    if not uploads:
        raise ValidationFailedError("Bitte mindestens eine Datei auswählen.")
    if len(uploads) > settings.max_upload_files:
        raise PayloadTooLargeError(
            f"Es sind höchstens {settings.max_upload_files} Dateien je Import erlaubt."
        )
    chosen = _chosen_types(entity_types, len(uploads))
    _check_target(session, user, target)  # before the expensive work

    budget = CellBudget(settings.max_cells_per_import)
    tables: list[tuple[ParsedTable, EntityType | None]] = []
    for upload, entity_type in zip(uploads, chosen, strict=True):
        parsed = parse_file(upload.filename, upload.content_type, upload.data, settings, budget)
        if entity_type is not None and len(parsed) > 1:
            raise ValidationFailedError(
                "Eine Datei enthält mehrere Tabellen. Bitte die Stammdatenart auf automatisch stellen."
            )
        tables += [(table, entity_type) for table in parsed]

    dataset = _resolve_target(session, user, target, is_synthetic=False)
    return _stage(session, user, ImportSource.UPLOAD, dataset, tables)


def _chosen_types(values: Sequence[str], count: int) -> list[EntityType | None]:
    if not values:
        return [None] * count
    if len(values) != count:
        raise ValidationFailedError("Die Anzahl der Stammdatenarten passt nicht zur Anzahl der Dateien.")
    try:
        return [None if value in ("", AUTO) else EntityType(value) for value in values]
    except ValueError:
        raise ValidationFailedError("Unbekannte Stammdatenart.") from None


def stage_from_adapter(
    session: Session, user: User, target: Target, source: ImportSource, adapter: SAPDataSourceAdapter
) -> ImportJob:
    _check_target(session, user, target)
    records = {et: list(adapter.fetch(et)) for et in adapter.available_entities()}
    dataset = _resolve_target(session, user, target, is_synthetic=source in _FICTIONAL_SOURCES)
    return stage_records(session, user, source, dataset, records)


def stage_records(
    session: Session,
    user: User,
    source: ImportSource,
    dataset: Dataset,
    records: Mapping[EntityType, Sequence[Mapping[str, Any]]],
) -> ImportJob:
    """Stage records of an adapter: one table per entity type, same checks as for files."""
    if not records:
        raise ValidationFailedError("Die Quelle liefert keine Stammdaten.")
    return _stage(session, user, source, dataset, [(_table_of(et, rows), et) for et, rows in records.items()])


def _table_of(entity_type: EntityType, rows: Sequence[Mapping[str, Any]]) -> ParsedTable:
    columns = list(dict.fromkeys(name for row in rows for name in row))
    parsed = [
        ParsedRow(number, {name: staging.to_raw(row.get(name)) for name in columns})
        for number, row in enumerate(rows, start=1)
    ]
    content = json.dumps([row.values for row in parsed], ensure_ascii=False).encode()
    return ParsedTable(
        filename=entity_type.value,
        file_format=_ADAPTER_FORMAT,
        hint=entity_type.value,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        columns=columns,
        rows=parsed,
    )


def _check_target(session: Session, user: User, target: Target) -> None:
    if (target.dataset_id is None) == (not (target.dataset_name or "").strip()):
        raise ValidationFailedError(
            "Bitte entweder einen vorhandenen Datensatz oder einen neuen Namen angeben."
        )
    if target.dataset_id is not None:
        access.get_dataset(session, user, target.dataset_id)


def _resolve_target(session: Session, user: User, target: Target, *, is_synthetic: bool) -> Dataset:
    if target.dataset_id is not None:
        return access.get_dataset(session, user, target.dataset_id)
    dataset = Dataset(
        name=(target.dataset_name or "").strip(), owner_id=user.id, is_synthetic=is_synthetic, description=""
    )
    session.add(dataset)
    session.flush()
    audit.record(session, user, "dataset.created", "dataset", dataset.id, dataset_id=dataset.id)
    return dataset


def _stage(
    session: Session,
    user: User,
    source: ImportSource,
    dataset: Dataset,
    tables: Sequence[tuple[ParsedTable, EntityType | None]],
) -> ImportJob:
    job = ImportJob(
        dataset_id=dataset.id, source=source, status=ImportStatus.INVALID, created_by=user.id, files=[]
    )
    parsed_rows: list[list[ParsedRow]] = []
    for position, (table, chosen) in enumerate(tables, start=1):
        entity_type = chosen or staging.detect_entity_type(table.hint, table.columns)
        job.files.append(
            ImportFile(
                position=position,
                filename=table.filename,
                file_format=table.file_format,
                size_bytes=table.size_bytes,
                sha256=table.sha256,
                entity_type=entity_type,
                source_columns=table.columns,
                column_mapping=staging.suggest_mapping(entity_type, table.columns) if entity_type else {},
                file_errors=list(table.errors),
                row_count=len(table.rows),
            )
        )
        parsed_rows.append(table.rows)
    session.add(job)
    session.flush()

    for file, rows in zip(job.files, parsed_rows, strict=True):
        results = list(_validate(file, [(row.number, row.values) for row in rows]))
        if rows:
            session.execute(
                insert(SourceRecord),
                [
                    {
                        "file_id": file.id,
                        "row_number": row.number,
                        "raw": row.values,
                        "status": result.status,
                        "errors": result.errors,
                    }
                    for row, result in zip(rows, results, strict=True)
                ],
            )
    _refresh_job_state(job, job.files)
    audit.record(
        session,
        user,
        "import.staged",
        "import",
        job.id,
        dataset_id=dataset.id,
        source=source.value,
        files=len(job.files),
        rows=sum(f.row_count for f in job.files),
        rejected=sum(f.rejected_count for f in job.files),
    )
    session.commit()
    return job


def _validate(file: ImportFile, rows: Sequence[tuple[int, Mapping[str, Any]]]) -> Iterator[staging.RowResult]:
    """Validate the rows and update the counters of the file."""
    file.valid_count = file.rejected_count = 0
    for result in staging.validate_rows(file.entity_type, file.column_mapping, file.source_columns, rows):
        if result.status is RowStatus.VALID:
            file.valid_count += 1
        else:
            file.rejected_count += 1
        yield result


def _refresh_job_state(job: ImportJob, files: Sequence[ImportFile]) -> None:
    """Recalculate file errors, which partly depend on the other files, and the job status."""
    any_rows = any(f.row_count for f in files)
    several_recognised = any(f.entity_type is not None for f in files) and len(files) > 1
    duplicates = staging.duplicate_entity_issues([f.entity_type for f in files])
    for file, duplicate in zip(files, duplicates, strict=True):
        issues = [e for e in file.file_errors if e["code"] in staging.PARSE_ERROR_CODES]
        if not issues:
            issues = staging.file_issues(
                file.entity_type,
                file.column_mapping,
                row_count=file.row_count,
                valid_count=file.valid_count,
                optional=several_recognised and _shares_upload(file, files),
                may_be_empty=any_rows and file.file_format == _ADAPTER_FORMAT,
            )
        file.file_errors = [*issues, *([duplicate] if duplicate else [])]
    blocked = any(staging.is_blocking(f.file_errors) for f in files)
    job.status = ImportStatus.INVALID if blocked else ImportStatus.STAGED


def _shares_upload(file: ImportFile, files: Sequence[ImportFile]) -> bool:
    """Only an extra sheet of a workbook may stay unknown, not a file that the user chose."""
    return sum(1 for other in files if other.sha256 == file.sha256) > 1


# --- changing a staged import -------------------------------------------------------------


def _locked(session: Session, job: ImportJob) -> list[ImportFile]:
    """Lock the job row and read its current state; parallel requests wait here."""
    session.refresh(job, with_for_update=True)
    return list(
        session.scalars(
            select(ImportFile)
            .where(ImportFile.job_id == job.id)
            .order_by(ImportFile.position)
            .execution_options(populate_existing=True)
        )
    )


def _require_open(job: ImportJob) -> None:
    if job.status not in _OPEN_STATES:
        state = "übernommen" if job.status is ImportStatus.COMMITTED else "verworfen"
        raise ConflictError(f"Der Import wurde bereits {state}.", code="import_closed")


def update_mapping(
    session: Session, user: User, job_id: uuid.UUID, file_id: uuid.UUID, payload: MappingUpdate
) -> ImportJob:
    """Replace entity type and mapping of one file and validate all its raw rows again."""
    job = access.get_import(session, user, job_id)
    files = _locked(session, job)
    _require_open(job)
    file = _file_of(files, file_id)
    mapping = _checked_mapping(payload, file.source_columns, _shown_columns(user, job, file))
    if not has_permission(user.role, Permission.PII_READ):
        _forbid_unmasking(user, job, file, payload.entity_type, mapping)
    file.entity_type = payload.entity_type
    file.column_mapping = mapping

    stored = session.execute(
        select(SourceRecord.id, SourceRecord.row_number, SourceRecord.raw)
        .where(SourceRecord.file_id == file.id)
        .order_by(SourceRecord.row_number, SourceRecord.id)
    ).all()
    results = _validate(file, [(row.row_number, row.raw) for row in stored])
    changes = [
        {"id": row.id, "status": result.status, "errors": result.errors}
        for row, result in zip(stored, results, strict=True)
    ]
    if changes:
        session.execute(update(SourceRecord), changes)
    _refresh_job_state(job, files)
    audit.record(
        session,
        user,
        "import.mapping_changed",
        "import",
        job.id,
        dataset_id=job.dataset_id,
        file=file.position,
        entity_type=file.entity_type.value,
        rejected=file.rejected_count,
    )
    session.commit()
    return job


def _file_of(files: Sequence[ImportFile], file_id: uuid.UUID) -> ImportFile:
    for file in files:
        if file.id == file_id:
            return file
    raise NotFoundError("Die Datei wurde in diesem Import nicht gefunden.")


def _forbid_unmasking(
    user: User, job: ImportJob, file: ImportFile, entity_type: EntityType, mapping: Mapping[str, str | None]
) -> None:
    """The mapping decides which cells are masked, so it must not move personal data to other fields.

    A column with an unknown name may contain anything. Only the person who uploaded the file knows it.
    """
    knows_file = job.source is ImportSource.UPLOAD and job.created_by == user.id
    unchanged = file.column_mapping if file.entity_type is entity_type else {}
    for name, column in mapping.items():
        if column is None or name in pii_fields(entity_type) or unchanged.get(name) == column:
            continue
        personal = staging.is_personal_column(column)
        if personal or (personal is None and not knows_file):
            raise ForbiddenError(
                "Diese Spalte kann personenbezogene Daten enthalten. Ihre Rolle darf sie nur einem "
                "geschützten Feld zuordnen."
            )


def _shown_columns(user: User, job: ImportJob, file: ImportFile) -> dict[str, str]:
    """Source column -> name for this user.

    Without a header line the first record becomes the column names. Unknown names are therefore
    hidden from roles that may not read personal data, except for the person who uploaded the file.
    """
    if has_permission(user.role, Permission.PII_READ) or (
        job.source is ImportSource.UPLOAD and job.created_by == user.id
    ):
        return {column: column for column in file.source_columns}
    return {
        column: f"Spalte {position} (Name ausgeblendet)"
        if staging.is_personal_column(column) is None
        else column
        for position, column in enumerate(file.source_columns, start=1)
    }


def _checked_mapping(
    payload: MappingUpdate, columns: Sequence[str], shown: Mapping[str, str]
) -> dict[str, str | None]:
    original = {alias: column for column, alias in shown.items()}
    requested = {name: original.get(c, c) if c else c for name, c in payload.column_mapping.items()}
    names = CATALOG[payload.entity_type].field_names
    if unknown := set(requested) - set(names):
        raise ValidationFailedError("Die Zuordnung enthält unbekannte Felder.", details=sorted(unknown))
    used = [source for source in requested.values() if source is not None]
    if set(used) - set(columns):
        raise ValidationFailedError("Die Zuordnung nennt Spalten, die es in der Datei nicht gibt.")
    if len(used) != len(set(used)):
        raise ValidationFailedError("Jede Spalte darf nur einem Feld zugeordnet werden.")
    return {name: requested.get(name) for name in names}


def discard_import(session: Session, user: User, job_id: uuid.UUID) -> ImportJob:
    """Close the import and remove its staged rows, which may contain personal data."""
    job = access.get_import(session, user, job_id)
    files = _locked(session, job)
    _require_open(job)
    session.execute(delete(SourceRecord).where(SourceRecord.file_id.in_([f.id for f in files])))
    for file in files:  # without a header line the first record became the column names
        file.source_columns, file.column_mapping = [], {}
    job.status = ImportStatus.DISCARDED
    job.finished_at = utcnow()
    audit.record(session, user, "import.discarded", "import", job.id, dataset_id=job.dataset_id)
    session.commit()
    return job


# --- commit -------------------------------------------------------------------------------


def commit_import(
    session: Session, user: User, job: ImportJob, accept_rejected: bool = False, label: str = ""
) -> DatasetSnapshot:
    """Create the next snapshot from the valid rows, all or nothing.

    Entity groups that the import does not contain are carried over from the latest snapshot.
    """
    try:
        # Lock order: data set, then job. The data set lock serialises version numbers.
        dataset = access.get_dataset(session, user, job.dataset_id, lock=True)
        files = _locked(session, job)
        _require_open(job)
        if job.status is ImportStatus.INVALID:
            raise ConflictError(
                "Der Import enthält Fehler auf Dateiebene und kann nicht übernommen werden.",
                code="import_invalid",
            )
        used = {f.entity_type: f for f in files if f.entity_type is not None and f.row_count}
        rejected = sum(f.rejected_count for f in used.values())
        if rejected and not accept_rejected:
            raise ConflictError(
                f"{rejected} abgelehnte Zeilen würden fehlen. Bitte ausdrücklich bestätigen.",
                code="rejected_rows",
                details={"rejected_count": rejected},
            )
        snapshot = create_snapshot(
            session,
            dataset,
            kind=SnapshotKind.IMPORT,
            created_by=user,
            parent=latest_snapshot(session, dataset.id),
            label=label.strip(),
            new_records={et: _valid_records(session, et, file) for et, file in used.items()},
        )
        job.status = ImportStatus.COMMITTED
        job.snapshot_id = snapshot.id
        job.finished_at = utcnow()
        if job.source not in _FICTIONAL_SOURCES:
            dataset.is_synthetic = False  # nobody can vouch for the origin of uploaded rows
        audit.record(
            session,
            user,
            "import.committed",
            "import",
            job.id,
            dataset_id=dataset.id,
            snapshot_id=str(snapshot.id),
            version=snapshot.version,
            rows=sum(f.valid_count for f in used.values()),
            rejected=rejected,
        )
        session.commit()
    except BaseException:
        session.rollback()
        raise
    return snapshot


def _valid_records(session: Session, entity_type: EntityType, file: ImportFile) -> list[dict[str, Any]]:
    entity = CATALOG[entity_type]
    stored = session.execute(
        select(SourceRecord.id, SourceRecord.raw)
        .where(SourceRecord.file_id == file.id, SourceRecord.status == RowStatus.VALID)
        .order_by(SourceRecord.row_number, SourceRecord.id)
    )
    records = []
    for row in stored:
        values = staging.normalize_row(entity, file.column_mapping, row.raw).values
        if values is None:
            raise AppError("Der Staging-Bestand ist nicht konsistent. Bitte die Datei erneut laden.")
        records.append(values | {"source_record_id": row.id})
    return records


# --- reading ------------------------------------------------------------------------------


def list_imports(
    session: Session,
    user: User,
    *,
    dataset_id: uuid.UUID | None,
    status: ImportStatus | None,
    page: int,
    page_size: int,
) -> Page[ImportJobOut]:
    conditions: list[ColumnElement[bool]] = [access.dataset_filter(user)]
    if dataset_id is not None:
        access.get_dataset(session, user, dataset_id)  # 404 instead of an empty list
        conditions.append(ImportJob.dataset_id == dataset_id)
    if status is not None:
        conditions.append(ImportJob.status == status)
    query = select(ImportJob).join(Dataset, Dataset.id == ImportJob.dataset_id).where(*conditions)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    jobs = session.scalars(
        query.options(selectinload(ImportJob.files), selectinload(ImportJob.dataset))
        .order_by(ImportJob.created_at.desc(), ImportJob.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return Page(items=imports_out(session, user, jobs), total=total, page=page, page_size=page_size)


def imports_out(session: Session, user: User, jobs: Sequence[ImportJob]) -> list[ImportJobOut]:
    users = user_refs(session, (j.created_by for j in jobs))
    snapshot_ids = [j.snapshot_id for j in jobs if j.snapshot_id]
    versions = {
        row.id: row.version
        for row in session.execute(
            select(DatasetSnapshot.id, DatasetSnapshot.version).where(DatasetSnapshot.id.in_(snapshot_ids))
        )
    }
    return [
        ImportJobOut(
            id=job.id,
            dataset_id=job.dataset_id,
            dataset_name=job.dataset.name,
            snapshot_id=job.snapshot_id,
            snapshot_version=versions.get(job.snapshot_id) if job.snapshot_id else None,
            source=job.source,
            status=job.status,
            created_at=job.created_at,
            finished_at=job.finished_at,
            created_by=users[job.created_by],
            files=[_file_out(f, _shown_columns(user, job, f)) for f in job.files],
            row_count=sum(f.row_count for f in job.files),
            valid_count=sum(f.valid_count for f in job.files),
            rejected_count=sum(f.rejected_count for f in job.files),
        )
        for job in jobs
    ]


def import_out(session: Session, user: User, job: ImportJob) -> ImportJobOut:
    return imports_out(session, user, [job])[0]


def _file_out(file: ImportFile, shown: Mapping[str, str]) -> ImportFileOut:
    used = {source for source in file.column_mapping.values() if source}
    return ImportFileOut(
        id=file.id,
        position=file.position,
        filename=file.filename,
        file_format=file.file_format,
        size_bytes=file.size_bytes,
        entity_type=file.entity_type,
        source_columns=[shown[c] for c in file.source_columns],
        column_mapping={n: shown.get(c, c) if c else c for n, c in file.column_mapping.items()},
        unmapped_columns=[shown[c] for c in file.source_columns if c not in used],
        file_errors=file.file_errors,
        row_count=file.row_count,
        valid_count=file.valid_count,
        rejected_count=file.rejected_count,
    )


def source_rows(
    session: Session,
    user: User,
    job_id: uuid.UUID,
    file_id: uuid.UUID,
    *,
    status: RowStatus | None,
    page: int,
    page_size: int,
) -> Page[SourceRowOut]:
    job = access.get_import(session, user, job_id)
    file = _file_of(job.files, file_id)
    query = select(SourceRecord).where(SourceRecord.file_id == file.id)
    if status is not None:
        query = query.where(SourceRecord.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(SourceRecord.row_number, SourceRecord.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    unmask = has_permission(user.role, Permission.PII_READ)
    shown = _shown_columns(user, job, file)
    items = [_row_out(file, row, shown, unmask=unmask) for row in rows]
    return Page(items=items, total=total, page=page, page_size=page_size)


def _row_out(file: ImportFile, row: SourceRecord, shown: Mapping[str, str], *, unmask: bool) -> SourceRowOut:
    normalized = None
    if row.status is RowStatus.VALID and file.entity_type is not None:
        values = staging.normalize_row(CATALOG[file.entity_type], file.column_mapping, row.raw).values
        normalized = visible_record(file.entity_type, values, unmask=unmask) if values else None
    raw = row.raw if unmask else _masked_raw(file, row)
    return SourceRowOut(
        row_number=row.row_number,
        status=row.status,
        raw={shown.get(column, column): value for column, value in raw.items()},
        normalized=normalized,
        errors=row.errors,
    )


def _masked_raw(file: ImportFile, row: SourceRecord) -> dict[str, Any]:
    """Show only cells that are known to be harmless: mapped to a field without personal data.

    Unmapped columns could contain anything, and shifted rows have values in the wrong column. A value
    that does not fit its field may belong to another one: a name in the date column stays hidden.
    """
    raw = row.raw
    visible: set[str] = set()
    if file.entity_type is not None and not staging.has_wrong_shape(raw, file.source_columns):
        unfit = {e["field"] for e in row.errors if e["code"] not in staging.KEY_ERROR_CODES}
        hidden = pii_fields(file.entity_type) | unfit
        visible = {source for name, source in file.column_mapping.items() if source and name not in hidden}
    return {column: value if column in visible else mask_value(value) for column, value in raw.items()}


def errors_csv(session: Session, user: User, job_id: uuid.UUID) -> bytes:
    """Error list for the data supplier. It contains no source values, only places and reasons."""
    job = access.get_import(session, user, job_id)
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(["Datei", "Zeile", "Feld", "Fehlercode", "Meldung"])
    for file in job.files:
        for issue in file.file_errors:
            writer.writerow(map(escape_cell, (file.filename, "", "", issue["code"], issue["message_de"])))
        rejected = session.execute(
            select(SourceRecord.row_number, SourceRecord.errors)
            .where(SourceRecord.file_id == file.id, SourceRecord.status == RowStatus.REJECTED)
            .order_by(SourceRecord.row_number, SourceRecord.id)
        )
        for row_number, errors in rejected:
            for error in errors:
                field = error["field"] or ""
                cells = (file.filename, row_number, field, error["code"], error["message_de"])
                writer.writerow(map(escape_cell, cells))
    return buffer.getvalue().encode("utf-8-sig")
