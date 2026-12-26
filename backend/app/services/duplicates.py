"""Review of possible duplicates. Nothing is merged: the result is a documented decision."""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import ConflictError, ValidationFailedError
from app.domain.catalog import CATALOG, pii_fields
from app.domain.dataset_view import is_blank
from app.domain.enums import DuplicateStatus, EntityType
from app.domain.masking import mask_value, visible_record
from app.domain.permissions import Permission, has_permission
from app.domain.workflow import DUPLICATE_TRANSITIONS, allowed_duplicate_targets
from app.models import ENTITY_MODELS, DuplicateCandidate, ReviewDecision, User
from app.repositories import access
from app.schemas.common import Page, SortOrder
from app.schemas.issues import DuplicateDetail, DuplicateOut, DuplicateReview, MatchComponent
from app.services import audit
from app.services.datasets import run_scope
from app.services.issues import decision_out, list_decisions
from app.services.refs import user_refs

DuplicateSort = Literal["score", "created_at", "status"]
SORT_COLUMNS: dict[str, ColumnElement[Any] | Any] = {
    "score": DuplicateCandidate.score,
    "created_at": DuplicateCandidate.created_at,
    "status": DuplicateCandidate.status,
}
COMMENT_REQUIRED = frozenset({DuplicateStatus.CONFIRMED, DuplicateStatus.NOT_DUPLICATE})
NOTICE_DE = (
    "Der Wert beschreibt die Ähnlichkeit der verglichenen Felder von 0 bis 100. Er ist keine "
    "Wahrscheinlichkeit dafür, dass es sich um dieselbe Person oder dasselbe Objekt handelt. "
    "Es wird nichts automatisch zusammengeführt oder gelöscht: Die Entscheidung trifft ein Mensch, "
    "die Umsetzung erfolgt im Quellsystem."
)
# Parts of a readable label, used as far as the entity has them.
NAME_FIELDS = ("organization_name", "first_name", "last_name", "manufacturer", "device_type", "serial_number")

type Records = Mapping[tuple[uuid.UUID, EntityType, str], dict[str, Any]]


def _sees_pii(user: User) -> bool:
    return has_permission(user.role, Permission.PII_READ)


def _load_records(session: Session, candidates: Sequence[DuplicateCandidate], *, unmask: bool) -> Records:
    """All records of the given pairs with one query per snapshot and entity group."""
    wanted: dict[tuple[uuid.UUID, EntityType], set[str]] = defaultdict(set)
    for c in candidates:
        wanted[c.snapshot_id, c.entity_type] |= {c.key_a, c.key_b}
    result: dict[tuple[uuid.UUID, EntityType, str], dict[str, Any]] = {}
    for (snapshot_id, entity_type), keys in wanted.items():
        model: Any = ENTITY_MODELS[entity_type]
        entity = CATALOG[entity_type]
        rows = session.execute(
            select(*(getattr(model, n) for n in entity.field_names)).where(
                model.snapshot_id == snapshot_id, getattr(model, entity.key).in_(keys)
            )
        ).mappings()
        for row in rows:
            record = visible_record(entity_type, dict(row), unmask=unmask)
            result[snapshot_id, entity_type, record[entity.key]] = record
    return result


def _label(record: Mapping[str, Any], key: str) -> str:
    """'Name, Straße Nr, PLZ Ort', built from the (possibly masked) record."""

    def join(*fields: str) -> str:
        return " ".join(str(record[f]).strip() for f in fields if not is_blank(record.get(f)))

    parts = (join(*NAME_FIELDS), join("street", "house_number"), join("postal_code", "city"))
    return ", ".join(p for p in parts if p) or key


def _out(candidate: DuplicateCandidate, records: Records) -> DuplicateOut:
    def label(key: str) -> str:
        return _label(records.get((candidate.snapshot_id, candidate.entity_type, key), {}), key)

    return DuplicateOut(
        id=candidate.id,
        run_id=candidate.run_id,
        dataset_id=candidate.dataset_id,
        entity_type=candidate.entity_type,
        key_a=candidate.key_a,
        key_b=candidate.key_b,
        label_a=label(candidate.key_a),
        label_b=label(candidate.key_b),
        score=candidate.score,
        method=candidate.method,
        matching_fields=[c["field"] for c in candidate.components if c["matched"]],
        status=candidate.status,
        created_at=candidate.created_at,
        reviewed_at=candidate.reviewed_at,
    )


def list_duplicates(
    session: Session,
    user: User,
    *,
    dataset_id: uuid.UUID | None,
    run_id: uuid.UUID | None,
    status: DuplicateStatus | None,
    entity_type: EntityType | None,
    min_score: float | None,
    sort: DuplicateSort,
    order: SortOrder,
    page: int,
    page_size: int,
) -> Page[DuplicateOut]:
    conditions = run_scope(session, user, DuplicateCandidate.run_id, dataset_id, run_id)
    if status is not None:
        conditions.append(DuplicateCandidate.status == status)
    if entity_type is not None:
        conditions.append(DuplicateCandidate.entity_type == entity_type)
    if min_score is not None:
        conditions.append(DuplicateCandidate.score >= min_score)
    total = session.scalar(select(func.count()).select_from(DuplicateCandidate).where(*conditions)) or 0
    column = SORT_COLUMNS[sort]
    candidates = session.scalars(
        select(DuplicateCandidate)
        .where(*conditions)
        .order_by(
            column.desc() if order == "desc" else column.asc(),
            DuplicateCandidate.key_a,
            DuplicateCandidate.key_b,
            DuplicateCandidate.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    records = _load_records(session, candidates, unmask=_sees_pii(user))
    return Page(items=[_out(c, records) for c in candidates], total=total, page=page, page_size=page_size)


def get_duplicate(session: Session, user: User, candidate_id: uuid.UUID) -> DuplicateDetail:
    return _detail(session, user, access.get_duplicate(session, user, candidate_id))


def _component(entity_type: EntityType, raw: dict[str, Any], *, unmask: bool) -> MatchComponent:
    component = MatchComponent.model_validate(raw)
    # Combined values such as a full name are no catalogue fields: treat them as personal, too.
    harmless = component.field in set(CATALOG[entity_type].field_names) - pii_fields(entity_type)
    if unmask or harmless:
        return component
    return component.model_copy(
        update={"value_a": mask_value(component.value_a), "value_b": mask_value(component.value_b)}
    )


def _detail(session: Session, user: User, candidate: DuplicateCandidate) -> DuplicateDetail:
    unmask = _sees_pii(user)
    records = _load_records(session, [candidate], unmask=unmask)
    decisions = list_decisions(session, "duplicate", candidate.id)
    users = user_refs(session, (d.decided_by for d in decisions))
    can_review = has_permission(user.role, Permission.DUPLICATE_REVIEW)
    return DuplicateDetail(
        **_out(candidate, records).model_dump(),
        components=[_component(candidate.entity_type, c, unmask=unmask) for c in candidate.components],
        record_a=records.get((candidate.snapshot_id, candidate.entity_type, candidate.key_a), {}),
        record_b=records.get((candidate.snapshot_id, candidate.entity_type, candidate.key_b), {}),
        blocking_keys=candidate.blocking_keys,
        decisions=[decision_out(d, users) for d in decisions],
        allowed_transitions=allowed_duplicate_targets(candidate.status) if can_review else [],
        notice_de=NOTICE_DE,
    )


def review(
    session: Session, user: User, candidate_id: uuid.UUID, payload: DuplicateReview
) -> DuplicateDetail:
    candidate = access.get_duplicate(session, user, candidate_id)
    session.refresh(candidate, with_for_update=True)
    previous, target, comment = candidate.status, payload.status, payload.comment.strip()
    if (previous, target) not in DUPLICATE_TRANSITIONS:
        raise ConflictError(
            "Dieser Statuswechsel ist nicht möglich.",
            code="invalid_transition",
            details={"from": previous.value, "to": target.value},
        )
    if target in COMMENT_REQUIRED and not comment:
        raise ValidationFailedError("Bitte begründen Sie diese Entscheidung.", code="comment_required")
    candidate.status = target
    if target is DuplicateStatus.IN_REVIEW:
        candidate.reviewed_at = None
    elif target in COMMENT_REQUIRED:
        candidate.reviewed_at = utcnow()
    session.add(
        ReviewDecision(
            subject_type="duplicate",
            subject_id=candidate.id,
            from_status=previous.value,
            to_status=target.value,
            comment=comment,
            decided_by=user.id,
        )
    )
    audit.record(
        session,
        user,
        "duplicate.status_changed",
        "duplicate",
        candidate.id,
        dataset_id=candidate.dataset_id,
        from_status=previous.value,
        to_status=target.value,
    )
    session.commit()
    return _detail(session, user, candidate)
