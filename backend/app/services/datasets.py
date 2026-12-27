"""Data sets: catalogue, overview, sharing, soft deletion and the record browser."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, Select, String, cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.clock import utcnow
from app.core.errors import ForbiddenError, NotFoundError, ValidationFailedError
from app.domain.catalog import CATALOG, pii_fields
from app.domain.enums import EntityType, ReadinessStatus, RunStatus
from app.domain.masking import visible_record
from app.domain.permissions import Permission, has_permission, roles_with
from app.models import (
    ENTITY_MODELS,
    AssessmentRun,
    Dataset,
    DatasetAccess,
    DatasetSnapshot,
    QualityIssue,
    User,
)
from app.repositories import access
from app.schemas.common import Page
from app.schemas.datasets import (
    CatalogEntity,
    CatalogField,
    DatasetAccessUpdate,
    DatasetDetail,
    DatasetOut,
    RecordsPage,
    SnapshotOut,
)
from app.services import audit
from app.services.refs import user_ref, user_refs


def catalog() -> list[CatalogEntity]:
    return [
        CatalogEntity(
            type=entity.type,
            label=entity.label_de,
            label_plural=entity.label_de_plural,
            origin=entity.origin,
            key=entity.key,
            fields=[
                CatalogField(
                    name=f.name,
                    label=f.label_de,
                    type=f.type,
                    is_key=f.name == entity.key,
                    max_length=f.max_length,
                    reference=f.ref,
                    enum_values=list(f.enum_values),
                    pii=f.pii,
                )
                for f in entity.fields
            ],
        )
        for entity in CATALOG.values()
    ]


def contains(column: ColumnElement[Any] | InstrumentedAttribute[Any], search: str) -> ColumnElement[bool]:
    """Case-insensitive substring match. Wildcards in the search text are taken literally."""
    # PostgreSQL text cannot hold NUL characters and rejects them as parameters.
    return column.icontains(search.replace("\x00", ""), autoescape=True)


def run_scope(
    session: Session,
    user: User,
    run_column: InstrumentedAttribute[uuid.UUID],
    dataset_id: uuid.UUID | None,
    run_id: uuid.UUID | None,
) -> list[ColumnElement[bool]]:
    """Conditions that limit findings to one run, or to the latest completed run per data set.

    Raises NotFoundError for a data set or run the caller may not see.
    """
    conditions: list[ColumnElement[bool]] = []
    if dataset_id is not None:
        access.get_dataset(session, user, dataset_id)
        conditions.append(AssessmentRun.dataset_id == dataset_id)
    if run_id is not None:
        access.get_run(session, user, run_id)
        conditions.append(AssessmentRun.id == run_id)
        return [run_column.in_(select(AssessmentRun.id).where(*conditions))]
    return [run_column.in_(latest_run_ids(user, *conditions))]


def latest_run_ids(user: User, *conditions: ColumnElement[bool]) -> Select[uuid.UUID]:
    """Latest completed run of every data set the user may see."""
    return (
        select(AssessmentRun.id)
        .join(Dataset, Dataset.id == AssessmentRun.dataset_id)
        .where(access.dataset_filter(user), AssessmentRun.status == RunStatus.COMPLETED, *conditions)
        .ext(distinct_on(AssessmentRun.dataset_id))
        .order_by(AssessmentRun.dataset_id, AssessmentRun.finished_at.desc().nulls_last(), AssessmentRun.id)
    )


def snapshots_out(session: Session, snapshots: Sequence[DatasetSnapshot]) -> dict[uuid.UUID, SnapshotOut]:
    ids = [s.id for s in snapshots]
    runs = {
        run.snapshot_id: run
        for run in session.execute(
            select(
                AssessmentRun.id,
                AssessmentRun.snapshot_id,
                AssessmentRun.score,
                AssessmentRun.readiness_status,
            )
            .where(AssessmentRun.snapshot_id.in_(ids), AssessmentRun.status == RunStatus.COMPLETED)
            .ext(distinct_on(AssessmentRun.snapshot_id))
            .order_by(
                AssessmentRun.snapshot_id, AssessmentRun.finished_at.desc().nulls_last(), AssessmentRun.id
            )
        )
    }
    active = set(
        session.scalars(
            select(AssessmentRun.snapshot_id).where(
                AssessmentRun.snapshot_id.in_(ids),
                AssessmentRun.status.in_((RunStatus.QUEUED, RunStatus.RUNNING)),
            )
        )
    )
    authors = user_refs(session, (s.created_by for s in snapshots))

    result = {}
    for s in snapshots:
        run = runs.get(s.id)
        if run is not None and run.readiness_status is not None:
            status = run.readiness_status
        else:
            status = ReadinessStatus.IN_PROGRESS if s.id in active else ReadinessStatus.NOT_ASSESSED
        result[s.id] = SnapshotOut(
            id=s.id,
            version=s.version,
            kind=s.kind,
            parent_id=s.parent_id,
            label=s.label,
            record_counts={EntityType(k): v for k, v in s.record_counts.items()},
            total_records=sum(s.record_counts.values()),
            created_at=s.created_at,
            created_by=authors.get(s.created_by) if s.created_by else None,
            latest_run_id=run.id if run else None,
            latest_score=run.score if run else None,
            readiness_status=status,
        )
    return result


def list_datasets(
    session: Session, user: User, *, search: str | None, page: int, page_size: int
) -> Page[DatasetOut]:
    query = select(Dataset).where(access.dataset_filter(user))
    if search:
        query = query.where(or_(contains(Dataset.name, search), contains(Dataset.description, search)))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    datasets = session.scalars(
        query.order_by(Dataset.created_at.desc(), Dataset.id).offset((page - 1) * page_size).limit(page_size)
    ).all()

    latest = {
        s.dataset_id: s
        for s in session.scalars(
            select(DatasetSnapshot)
            .where(DatasetSnapshot.dataset_id.in_([d.id for d in datasets]))
            .ext(distinct_on(DatasetSnapshot.dataset_id))
            .order_by(DatasetSnapshot.dataset_id, DatasetSnapshot.version.desc())
        )
    }
    snapshots = snapshots_out(session, list(latest.values()))
    owners = user_refs(session, (d.owner_id for d in datasets))
    items = [
        DatasetOut(
            id=d.id,
            name=d.name,
            description=d.description,
            owner=owners[d.owner_id],
            is_synthetic=d.is_synthetic,
            created_at=d.created_at,
            latest_snapshot=snapshots[latest[d.id].id] if d.id in latest else None,
        )
        for d in datasets
    ]
    return Page(items=items, total=total, page=page, page_size=page_size)


def _can_share(user: User, dataset: Dataset) -> bool:
    """Owners share their own data sets. A role that only reads changes nothing, not even as owner."""
    if has_permission(user.role, Permission.USER_MANAGE):
        return True
    return dataset.owner_id == user.id and has_permission(user.role, Permission.DATASET_IMPORT)


def dataset_detail(session: Session, user: User, dataset: Dataset) -> DatasetDetail:
    rows = session.scalars(
        select(DatasetSnapshot)
        .where(DatasetSnapshot.dataset_id == dataset.id)
        .order_by(DatasetSnapshot.version.desc())
    ).all()
    by_id = snapshots_out(session, rows)
    snapshots = [by_id[s.id] for s in rows]
    shared = user_refs(
        session,
        session.scalars(select(DatasetAccess.user_id).where(DatasetAccess.dataset_id == dataset.id)),
    )
    return DatasetDetail(
        id=dataset.id,
        name=dataset.name,
        description=dataset.description,
        owner=user_ref(session, dataset.owner_id),
        is_synthetic=dataset.is_synthetic,
        created_at=dataset.created_at,
        latest_snapshot=snapshots[0] if snapshots else None,
        snapshots=snapshots,
        shared_with=sorted(shared.values(), key=lambda u: (u.display_name, str(u.id))),
        can_share=_can_share(user, dataset),
    )


def get_dataset(session: Session, user: User, dataset_id: uuid.UUID) -> DatasetDetail:
    return dataset_detail(session, user, access.get_dataset(session, user, dataset_id))


def delete_dataset(session: Session, user: User, dataset_id: uuid.UUID) -> None:
    """Soft deletion. `purge` in app.cli removes the data for good after the retention period."""
    dataset = access.get_dataset(session, user, dataset_id, lock=True)
    dataset.deleted_at = utcnow()
    audit.record(session, user, "dataset.deleted", "dataset", dataset.id, dataset_id=dataset.id)
    session.commit()


def update_access(
    session: Session, user: User, dataset_id: uuid.UUID, payload: DatasetAccessUpdate
) -> DatasetDetail:
    dataset = access.get_dataset(session, user, dataset_id, lock=True)
    if not _can_share(user, dataset):
        raise ForbiddenError("Freigaben ändern nur der Besitzer, die SAP-Beratung oder die Administration.")
    wanted = set(payload.user_ids) - {dataset.owner_id}
    current = set(
        session.scalars(select(DatasetAccess.user_id).where(DatasetAccess.dataset_id == dataset.id))
    )
    added, removed = wanted - current, current - wanted
    active = set(session.scalars(select(User.id).where(User.id.in_(added), User.is_active.is_(True))))
    if added - active:
        raise ValidationFailedError(
            "Mindestens eine ausgewählte Person existiert nicht oder ist nicht aktiv.",
            details={"unknown_user_ids": sorted(str(i) for i in added - active)},
        )
    session.execute(
        delete(DatasetAccess).where(
            DatasetAccess.dataset_id == dataset.id, DatasetAccess.user_id.in_(removed)
        )
    )
    session.add_all(DatasetAccess(dataset_id=dataset.id, user_id=user_id) for user_id in added)
    # Nobody stays responsible for findings they can no longer open.
    lost = select(User.id).where(
        User.id.in_(removed), User.role.not_in(roles_with(Permission.DATASET_READ_ALL))
    )
    released = session.execute(
        update(QualityIssue)
        .where(QualityIssue.dataset_id == dataset.id, QualityIssue.assigned_to.in_(lost))
        .values(assigned_to=None)
        .returning(QualityIssue.id)
    ).all()
    if added or removed:
        audit.record(
            session,
            user,
            "dataset.shared",
            "dataset",
            dataset.id,
            dataset_id=dataset.id,
            added=sorted(str(i) for i in added),
            removed=sorted(str(i) for i in removed),
            **({"assignments_removed": len(released)} if released else {}),
        )
    session.commit()
    return dataset_detail(session, user, dataset)


def browse_records(
    session: Session,
    user: User,
    dataset_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    entity_type: EntityType,
    *,
    search: str | None,
    unmask: bool,
    page: int,
    page_size: int,
) -> RecordsPage:
    snapshot = access.get_snapshot(session, user, snapshot_id)
    if snapshot.dataset_id != dataset_id:
        raise NotFoundError("Die Datenversion wurde nicht gefunden.")
    if unmask and not has_permission(user.role, Permission.PII_READ):
        raise ForbiddenError("Ihre Rolle darf personenbezogene Daten nicht einsehen.")

    model: Any = ENTITY_MODELS[entity_type]
    entity = CATALOG[entity_type]
    hidden = pii_fields(entity_type)
    query = select(*(getattr(model, n) for n in entity.field_names)).where(model.snapshot_id == snapshot.id)
    if search:
        # Personal columns are left out: a hit would reveal the hidden value.
        searchable = [getattr(model, n) for n in entity.field_names if n not in hidden]
        query = query.where(or_(*(contains(cast(c, String), search) for c in searchable)))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.execute(
        query.order_by(getattr(model, entity.key)).offset((page - 1) * page_size).limit(page_size)
    ).mappings()
    items = [visible_record(entity_type, dict(r), unmask=unmask) for r in rows]
    if unmask and hidden and items:
        audit.record(
            session,
            user,
            "records.unmasked",
            "snapshot",
            snapshot.id,
            dataset_id=dataset_id,
            entity_type=entity_type.value,
            records=len(items),
        )
        session.commit()
    return RecordsPage(
        entity_type=entity_type,
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        masked_fields=[] if unmask else [n for n in entity.field_names if n in hidden],
    )
