"""Reading and creating immutable snapshots of normalised master data."""

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import func, insert, literal, select
from sqlalchemy.orm import Session

from app.domain.catalog import CATALOG
from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType, SnapshotKind
from app.models import ENTITY_MODELS, Dataset, DatasetSnapshot, User


def _columns(entity_type: EntityType) -> list[Any]:
    model = ENTITY_MODELS[entity_type]
    return [getattr(model, name) for name in CATALOG[entity_type].field_names]


def load_view(session: Session, snapshot_id: uuid.UUID) -> DatasetView:
    """Load a whole snapshot, ordered by business key so that analyses are deterministic."""
    records: dict[EntityType, Sequence[Mapping[str, Any]]] = {}
    for entity_type, model in ENTITY_MODELS.items():
        key = getattr(model, CATALOG[entity_type].key)
        rows = session.execute(
            select(*_columns(entity_type)).where(model.snapshot_id == snapshot_id).order_by(key)
        )
        records[entity_type] = [dict(r) for r in rows.mappings()]
    return DatasetView(records)


def get_record(
    session: Session, snapshot_id: uuid.UUID, entity_type: EntityType, key: str
) -> dict[str, Any] | None:
    model = ENTITY_MODELS[entity_type]
    row = (
        session.execute(
            select(*_columns(entity_type)).where(
                model.snapshot_id == snapshot_id, getattr(model, CATALOG[entity_type].key) == key
            )
        )
        .mappings()
        .first()
    )
    return None if row is None else dict(row)


def next_version(session: Session, dataset: Dataset) -> int:
    """Call with the data set row locked (access.get_dataset(..., lock=True))."""
    current = session.scalar(
        select(func.max(DatasetSnapshot.version)).where(DatasetSnapshot.dataset_id == dataset.id)
    )
    return (current or 0) + 1


def latest_snapshot(session: Session, dataset_id: uuid.UUID) -> DatasetSnapshot | None:
    return session.scalar(
        select(DatasetSnapshot)
        .where(DatasetSnapshot.dataset_id == dataset_id)
        .order_by(DatasetSnapshot.version.desc())
        .limit(1)
    )


def create_snapshot(
    session: Session,
    dataset: Dataset,
    *,
    kind: SnapshotKind,
    created_by: User | None,
    parent: DatasetSnapshot | None = None,
    label: str = "",
    new_records: Mapping[EntityType, Sequence[Mapping[str, Any]]] | None = None,
    changes: Mapping[tuple[EntityType, str], Mapping[str, Any]] | None = None,
) -> DatasetSnapshot:
    """Create the next version inside the caller's transaction.

    Entity groups in `new_records` are taken from there (rows may carry `source_record_id`).
    All other groups are copied from `parent`. `changes` overrides single fields of copied
    records: {(entity_type, business key): {field: value}}. The parent itself is never changed.
    """
    snapshot = DatasetSnapshot(
        dataset_id=dataset.id,
        version=next_version(session, dataset),
        kind=kind,
        parent_id=parent.id if parent else None,
        label=label,
        record_counts={},
        created_by=created_by.id if created_by else None,
    )
    session.add(snapshot)
    session.flush()

    new_records = new_records or {}
    changes = changes or {}
    counts: dict[str, int] = {}
    for entity_type, model in ENTITY_MODELS.items():
        key = CATALOG[entity_type].key
        names = [*CATALOG[entity_type].field_names, "source_record_id"]
        if entity_type in new_records:
            rows = [
                {n: r.get(n) for n in names} | {"snapshot_id": snapshot.id} for r in new_records[entity_type]
            ]
            if rows:
                session.execute(insert(model), rows)
            counts[entity_type.value] = len(rows)
            continue
        if parent is None:
            counts[entity_type.value] = 0
            continue

        changed = {k: v for (et, k), v in changes.items() if et == entity_type}
        copied = select(literal(snapshot.id), *(getattr(model, n) for n in names)).where(
            model.snapshot_id == parent.id, getattr(model, key).not_in(changed)
        )
        session.execute(insert(model).from_select(["snapshot_id", *names], copied))
        if changed:
            originals = session.execute(
                select(*(getattr(model, n) for n in names)).where(
                    model.snapshot_id == parent.id, getattr(model, key).in_(changed)
                )
            ).mappings()
            session.execute(
                insert(model),
                [dict(o) | dict(changed[o[key]]) | {"snapshot_id": snapshot.id} for o in originals],
            )
        counts[entity_type.value] = (
            session.scalar(select(func.count()).select_from(model).where(model.snapshot_id == snapshot.id))
            or 0
        )
    snapshot.record_counts = counts
    session.flush()
    return snapshot
