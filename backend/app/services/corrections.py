"""Correction proposals, their four-eyes decision and the corrected snapshot."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.domain.catalog import CATALOG, EntityDef
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, IssueStatus, ProposalStatus, SnapshotKind
from app.models import CorrectionProposal, Dataset, DatasetSnapshot, QualityIssue, ReviewDecision, User
from app.repositories import access
from app.repositories.snapshots import create_snapshot, get_record, latest_snapshot
from app.schemas.common import Page
from app.schemas.issues import (
    ApplyCorrections,
    ApplyResult,
    IssueDetail,
    ProposalCreate,
    ProposalDecision,
    ProposalOut,
    RecordChangeCreate,
)
from app.services import audit
from app.services.issues import change_status, issue_detail, lock_issue, proposal_out
from app.services.refs import user_refs
from app.services.staging import normalize_row

type Value = str | int | date | None


def parse_value(entity: EntityDef, field: str, raw: str | None) -> Value:
    """Validate and normalise a proposed value with the same rules as an import. Blank clears it."""
    names = {entity.key: entity.key, field: field}
    result = normalize_row(entity, names, {entity.key: "-", field: raw})
    if result.values is None:
        raise ValidationFailedError(result.errors[0]["message_de"] or "Der Wert ist ungültig.")
    value: Value = result.values[field]
    return value


def _as_text(value: Any) -> str | None:
    if is_blank(value):
        return None
    return value.isoformat() if isinstance(value, date) else str(value)


def propose(session: Session, user: User, issue_id: uuid.UUID, payload: ProposalCreate) -> IssueDetail:
    # Lock order is always data set, then issue (same as in decide and apply).
    access.get_dataset(session, user, access.get_issue(session, user, issue_id).dataset_id, lock=True)
    issue = lock_issue(session, user, issue_id)
    if issue.status not in (IssueStatus.OPEN, IssueStatus.IN_REVIEW):
        raise ConflictError(
            "Korrekturen können nur für offene Befunde oder Befunde in Prüfung vorgeschlagen werden.",
            code="invalid_transition",
        )
    target = _Target(issue.dataset_id, issue.snapshot_id, issue.entity_type, issue.entity_id)
    _add_proposal(session, user, target, payload, issue)
    if issue.status is IssueStatus.OPEN:
        change_status(session, user, issue, IssueStatus.IN_REVIEW)
    session.commit()
    return issue_detail(session, user, issue)


def propose_change(session: Session, user: User, payload: RecordChangeCreate) -> ProposalOut:
    """Propose a new value for any record of the latest version, whether or not a rule reported it."""
    snapshot = access.get_snapshot(session, user, payload.snapshot_id)
    access.get_dataset(session, user, snapshot.dataset_id, lock=True)
    target = _Target(snapshot.dataset_id, snapshot.id, payload.entity_type, payload.entity_id)
    proposal = _add_proposal(session, user, target, payload, None)
    session.commit()
    return _out(session, user, proposal)


@dataclass(frozen=True, slots=True)
class _Target:
    dataset_id: uuid.UUID
    snapshot_id: uuid.UUID
    entity_type: EntityType
    entity_id: str


def _add_proposal(
    session: Session, user: User, target: _Target, payload: ProposalCreate, issue: QualityIssue | None
) -> CorrectionProposal:
    _require_latest(session, target.dataset_id, target.snapshot_id)
    entity = CATALOG[target.entity_type]
    if payload.field not in entity.field_names:
        raise ValidationFailedError(f"Das Feld „{payload.field}“ gibt es bei {entity.label_de} nicht.")
    if payload.field == entity.key:
        raise ValidationFailedError("Der Schlüssel eines Datensatzes kann nicht geändert werden.")
    reason = payload.reason.strip()
    if not reason:
        raise ValidationFailedError("Bitte begründen Sie den Vorschlag.")
    record = get_record(session, target.snapshot_id, target.entity_type, target.entity_id)
    if record is None:
        raise ConflictError("Der betroffene Datensatz ist in dieser Datenversion nicht vorhanden.")
    old_value = _as_text(record[payload.field])
    new_value = _as_text(parse_value(entity, payload.field, payload.new_value))
    ref = entity.field(payload.field).ref
    if ref and new_value and get_record(session, target.snapshot_id, ref, new_value) is None:
        raise ValidationFailedError(
            f"{CATALOG[ref].label_de} „{new_value}“ gibt es in dieser Datenversion nicht. "
            "Der Verweis muss auf einen vorhandenen Datensatz zeigen.",
            code="reference_missing",
        )
    if new_value == old_value:
        raise ValidationFailedError("Der vorgeschlagene Wert entspricht dem vorhandenen Wert.")

    proposal = CorrectionProposal(
        issue_id=issue.id if issue else None,
        dataset_id=target.dataset_id,
        snapshot_id=target.snapshot_id,
        entity_type=target.entity_type,
        entity_id=target.entity_id,
        field=payload.field,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
        proposed_by=user.id,
    )
    session.add(proposal)
    session.flush()
    _log(session, user, proposal, "proposal.created")
    return proposal


def _log(session: Session, user: User, proposal: CorrectionProposal, action: str) -> None:
    """Field name and record key only; the values may be personal data."""
    context = {"entity_type": proposal.entity_type.value, "entity_id": proposal.entity_id}
    if proposal.issue_id is not None:
        context["issue_id"] = str(proposal.issue_id)
    audit.record(
        session,
        user,
        action,
        "proposal",
        proposal.id,
        dataset_id=proposal.dataset_id,
        field=proposal.field,
        **context,
    )


def _out(session: Session, user: User, proposal: CorrectionProposal) -> ProposalOut:
    version = session.get_one(DatasetSnapshot, proposal.snapshot_id).version
    issue = session.get_one(QualityIssue, proposal.issue_id) if proposal.issue_id else None
    users = user_refs(session, [proposal.proposed_by])
    latest = _latest_version(session, proposal.dataset_id)
    return proposal_out(user, proposal, issue.status if issue else None, version, latest, users)


def _latest_version(session: Session, dataset_id: uuid.UUID) -> int:
    latest = latest_snapshot(session, dataset_id)
    return latest.version if latest else 0


def list_proposals(
    session: Session,
    user: User,
    *,
    dataset_id: uuid.UUID,
    snapshot_id: uuid.UUID | None,
    statuses: Sequence[ProposalStatus],
    page: int,
    page_size: int,
) -> Page[ProposalOut]:
    """All proposals of a data set, newest first, with and without a finding."""
    dataset = access.get_dataset(session, user, dataset_id)
    conditions = [CorrectionProposal.dataset_id == dataset.id]
    if snapshot_id is not None:
        conditions.append(CorrectionProposal.snapshot_id == snapshot_id)
    if statuses:
        conditions.append(CorrectionProposal.status.in_(statuses))
    total = session.scalar(select(func.count()).select_from(CorrectionProposal).where(*conditions)) or 0
    rows = session.execute(
        select(CorrectionProposal, DatasetSnapshot.version, QualityIssue.status)
        .join(DatasetSnapshot, DatasetSnapshot.id == CorrectionProposal.snapshot_id)
        .outerjoin(QualityIssue, QualityIssue.id == CorrectionProposal.issue_id)
        .where(*conditions)
        .order_by(CorrectionProposal.created_at.desc(), CorrectionProposal.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    users = user_refs(session, (proposal.proposed_by for proposal, _, _ in rows))
    latest = _latest_version(session, dataset.id)
    items = [
        proposal_out(user, proposal, status, version, latest, users) for proposal, version, status in rows
    ]
    return Page(items=items, total=total, page=page, page_size=page_size)


def _get_proposal(session: Session, user: User, proposal_id: uuid.UUID) -> CorrectionProposal:
    proposal = session.scalar(
        select(CorrectionProposal)
        .join(Dataset, Dataset.id == CorrectionProposal.dataset_id)
        .where(CorrectionProposal.id == proposal_id, access.dataset_filter(user))
    )
    if proposal is None:
        raise NotFoundError("Der Korrekturvorschlag wurde nicht gefunden.")
    return proposal


def decide(session: Session, user: User, proposal_id: uuid.UUID, payload: ProposalDecision) -> ProposalOut:
    proposal = _get_proposal(session, user, proposal_id)
    # The data set lock also serialises approvals of two issues that touch the same field.
    access.get_dataset(session, user, proposal.dataset_id, lock=True)
    issue = lock_issue(session, user, proposal.issue_id) if proposal.issue_id else None
    session.refresh(proposal, with_for_update=True)

    if proposal.proposed_by == user.id:
        raise ForbiddenError(
            "Vier-Augen-Prinzip: Über den eigenen Vorschlag muss eine andere Person entscheiden.",
            code="four_eyes",
        )
    previous, target = proposal.status, ProposalStatus(payload.decision)
    # Without a finding there is nothing to reopen, so the approval itself can be taken back.
    revoked = issue is None and previous is ProposalStatus.APPROVED and target is ProposalStatus.REJECTED
    if previous is not ProposalStatus.PROPOSED and not revoked:
        raise ConflictError("Über diesen Vorschlag wurde bereits entschieden.", code="already_decided")
    if issue is not None and issue.status not in (IssueStatus.IN_REVIEW, IssueStatus.APPROVED):
        raise ConflictError("Der Befund ist nicht in Prüfung.", code="invalid_transition")

    comment = payload.comment.strip()
    if target is ProposalStatus.REJECTED and not comment:
        raise ValidationFailedError("Bitte begründen Sie die Ablehnung.", code="comment_required")
    if target is ProposalStatus.APPROVED:
        _require_latest(session, proposal.dataset_id, proposal.snapshot_id)
        if _field_has_approved_proposal(session, proposal):
            raise ConflictError(
                "Für dieses Feld ist bereits eine andere Korrektur freigegeben.",
                code="field_already_approved",
            )

    proposal.status = target
    session.add(
        ReviewDecision(
            subject_type="proposal",
            subject_id=proposal.id,
            from_status=previous.value,
            to_status=target.value,
            comment=comment,
            decided_by=user.id,
        )
    )
    _log(session, user, proposal, f"proposal.{target.value}")
    session.flush()
    if issue is not None and issue.status is IssueStatus.IN_REVIEW:
        if target is ProposalStatus.APPROVED:
            change_status(session, user, issue, IssueStatus.APPROVED, comment)
        elif not _has_pending_proposal(session, issue):
            change_status(session, user, issue, IssueStatus.REJECTED, comment)
    session.commit()
    return _out(session, user, proposal)


def _field_has_approved_proposal(session: Session, proposal: CorrectionProposal) -> bool:
    return (
        session.scalar(
            select(CorrectionProposal.id)
            .where(
                CorrectionProposal.snapshot_id == proposal.snapshot_id,
                CorrectionProposal.entity_type == proposal.entity_type,
                CorrectionProposal.entity_id == proposal.entity_id,
                CorrectionProposal.field == proposal.field,
                CorrectionProposal.status == ProposalStatus.APPROVED,
            )
            .limit(1)
        )
        is not None
    )


def _has_pending_proposal(session: Session, issue: QualityIssue) -> bool:
    return bool(
        session.scalar(
            select(func.count())
            .select_from(CorrectionProposal)
            .where(
                CorrectionProposal.issue_id == issue.id, CorrectionProposal.status == ProposalStatus.PROPOSED
            )
        )
    )


def _require_latest(session: Session, dataset_id: uuid.UUID, snapshot_id: uuid.UUID) -> None:
    latest = latest_snapshot(session, dataset_id)
    if latest is None or latest.id != snapshot_id:
        raise ConflictError(
            "Es gibt bereits eine neuere Datenversion. Korrekturen sind nur für die neueste Version möglich.",
            code="snapshot_outdated",
        )


def apply(session: Session, user: User, dataset_id: uuid.UUID, payload: ApplyCorrections) -> ApplyResult:
    """Build the next snapshot from all approved proposals. The source snapshot is never changed."""
    dataset = access.get_dataset(session, user, dataset_id, lock=True)
    parent = access.get_snapshot(session, user, payload.snapshot_id)
    if parent.dataset_id != dataset.id:
        raise NotFoundError("Die Datenversion wurde nicht gefunden.")
    _require_latest(session, dataset.id, parent.id)

    # Lock the issues first: a review that is reopened at the same moment is then left out.
    approved = (
        CorrectionProposal.snapshot_id == parent.id,
        CorrectionProposal.status == ProposalStatus.APPROVED,
    )
    issues = {
        issue.id: issue
        for issue in session.scalars(
            select(QualityIssue)
            .where(
                QualityIssue.id.in_(select(CorrectionProposal.issue_id).where(*approved)),
                QualityIssue.status == IssueStatus.APPROVED,
            )
            .order_by(QualityIssue.id)
            .with_for_update()
        )
    }
    proposals = session.scalars(
        select(CorrectionProposal)
        .where(*approved, or_(CorrectionProposal.issue_id.in_(issues), CorrectionProposal.issue_id.is_(None)))
        .order_by(CorrectionProposal.id)
        .with_for_update()
    ).all()
    if not proposals:
        raise ConflictError(
            "Für diese Datenversion gibt es keine freigegebenen Korrekturen.", code="nothing_to_apply"
        )

    changes: dict[tuple[EntityType, str], dict[str, Any]] = defaultdict(dict)
    for proposal in proposals:
        changes[proposal.entity_type, proposal.entity_id][proposal.field] = _checked_value(session, proposal)
    snapshot = create_snapshot(
        session,
        dataset,
        kind=SnapshotKind.CORRECTED,
        created_by=user,
        parent=parent,
        label=payload.label.strip(),
        changes=changes,
    )
    for proposal in proposals:
        proposal.status = ProposalStatus.APPLIED
        proposal.applied_snapshot_id = snapshot.id
    for issue in issues.values():
        change_status(session, user, issue, IssueStatus.RESOLVED, applied_snapshot_id=str(snapshot.id))
    audit.record(
        session,
        user,
        "snapshot.corrected",
        "snapshot",
        snapshot.id,
        dataset_id=dataset.id,
        version=snapshot.version,
        parent_version=parent.version,
        proposals=len(proposals),
        records=len(changes),
    )
    session.commit()
    return ApplyResult(snapshot_id=snapshot.id, snapshot_version=snapshot.version, applied=len(proposals))


def _checked_value(session: Session, proposal: CorrectionProposal) -> Value:
    record = get_record(session, proposal.snapshot_id, proposal.entity_type, proposal.entity_id)
    if record is None or _as_text(record[proposal.field]) != proposal.old_value:
        raise ConflictError(
            "Ein Datensatz stimmt nicht mehr mit dem Vorschlag überein. Es wurde nichts geändert.",
            code="old_value_mismatch",
            details={"proposal_id": str(proposal.id)},
        )
    return parse_value(CATALOG[proposal.entity_type], proposal.field, proposal.new_value)
