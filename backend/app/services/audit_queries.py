"""Reading the audit trail."""

import uuid
from collections.abc import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models import AuditEvent, Dataset, MappingProfile, MigrationProfile, User
from app.schemas.common import Page, TimelineEntry
from app.services.audit import ACTION_LABELS

# details that hold user ids
_PEOPLE_KEYS = ("assigned_to", "added", "removed")


def timeline_entries(session: Session, events: Sequence[AuditEvent]) -> list[TimelineEntry]:
    """Add the names behind the stored ids. Users are never deleted, only deactivated."""
    people = {event.id: _people_in(event) for event in events}
    accounts = _names(session, User, User.display_name, [i for ids in people.values() for i in ids])
    datasets = _names(session, Dataset, Dataset.name, (e.dataset_id for e in events))
    profiles = _names(
        session, MigrationProfile, MigrationProfile.name_de, _object_ids(events, "profile")
    ) | _names(session, MappingProfile, MappingProfile.name_de, _object_ids(events, "mapping_profile"))
    named = {"user": accounts, "dataset": datasets, "profile": profiles, "mapping_profile": profiles}
    return [
        TimelineEntry(
            id=event.id,
            created_at=event.created_at,
            actor_name=event.actor_name,
            action=event.action,
            action_label=ACTION_LABELS.get(event.action, event.action),
            object_type=event.object_type,
            object_id=event.object_id,
            dataset_id=event.dataset_id,
            details=event.details,
            object_name=named.get(event.object_type, {}).get(event.object_id or ""),
            dataset_name=datasets.get(str(event.dataset_id)),
            people={i: accounts[i] for i in people[event.id] if i in accounts and i != event.object_id},
        )
        for event in events
    ]


def _people_in(event: AuditEvent) -> list[str]:
    found = [event.object_id] if event.object_type == "user" and event.object_id else []
    for key in _PEOPLE_KEYS:
        value = event.details.get(key)
        found += value if isinstance(value, list) else [value] if value else []
    return found


def _object_ids(events: Sequence[AuditEvent], object_type: str) -> list[str | None]:
    return [e.object_id for e in events if e.object_type == object_type]


def _names(
    session: Session,
    model: type[User | Dataset | MigrationProfile | MappingProfile],
    column: InstrumentedAttribute[str],
    ids: Iterable[object],
) -> dict[str, str]:
    wanted = {uuid.UUID(str(i)) for i in ids if i is not None}
    if not wanted:
        return {}
    return {
        str(key): name for key, name in session.execute(select(model.id, column).where(model.id.in_(wanted)))
    }


def list_events(
    session: Session,
    *,
    dataset_id: uuid.UUID | None,
    action: str | None,
    object_type: str | None,
    page: int,
    page_size: int,
) -> Page[TimelineEntry]:
    """Newest first. Includes events of deleted data sets: that is what an audit trail is for."""
    query = select(AuditEvent)
    if dataset_id is not None:
        query = query.where(AuditEvent.dataset_id == dataset_id)
    if action is not None:
        query = query.where(AuditEvent.action == action)
    if object_type is not None:
        query = query.where(AuditEvent.object_type == object_type)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    events = session.scalars(
        query.order_by(AuditEvent.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page(items=timeline_entries(session, events), total=total, page=page, page_size=page_size)
