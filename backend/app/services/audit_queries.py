"""Reading the audit trail."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditEvent
from app.schemas.common import Page, TimelineEntry
from app.services.audit import ACTION_LABELS


def timeline_entry(event: AuditEvent) -> TimelineEntry:
    return TimelineEntry(
        id=event.id,
        created_at=event.created_at,
        actor_name=event.actor_name,
        action=event.action,
        action_label=ACTION_LABELS.get(event.action, event.action),
        object_type=event.object_type,
        object_id=event.object_id,
        dataset_id=event.dataset_id,
        details=event.details,
    )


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
    )
    return Page(items=[timeline_entry(e) for e in events], total=total, page=page, page_size=page_size)
