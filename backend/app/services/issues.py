"""Review of findings: list, detail, status changes, assignment and comments."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, case, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.clock import utcnow
from app.core.errors import ConflictError, ForbiddenError, ValidationFailedError
from app.domain.catalog import pii_fields
from app.domain.enums import (
    EntityType,
    IssueStatus,
    ProposalStatus,
    RuleCategory,
    RunStatus,
    Severity,
)
from app.domain.masking import mask_value, visible_record
from app.domain.permissions import ROLE_PERMISSIONS, Permission, has_permission, roles_with
from app.domain.workflow import ISSUE_COMMENT_REQUIRED, ISSUE_TRANSITIONS, allowed_issue_targets
from app.models import (
    AssessmentRun,
    AuditEvent,
    CorrectionProposal,
    Dataset,
    DatasetAccess,
    DatasetSnapshot,
    IssueComment,
    QualityIssue,
    QualityRule,
    ReviewDecision,
    User,
)
from app.repositories import access
from app.repositories.snapshots import get_record, latest_snapshot
from app.schemas.common import Page, SortOrder, UserRef
from app.schemas.issues import (
    CommentCreate,
    CommentOut,
    DecisionOut,
    IssueAssign,
    IssueDetail,
    IssueOut,
    IssueTransition,
    PreviousDecision,
    ProposalOut,
)
from app.services import audit
from app.services.audit_queries import timeline_entries
from app.services.datasets import contains, run_scope
from app.services.refs import user_refs

IssueSort = Literal["created_at", "severity", "rule_code", "status", "entity_id"]
OPEN_STATUSES = (IssueStatus.OPEN, IssueStatus.IN_REVIEW)


def _rank(column: InstrumentedAttribute[Any], values: Sequence[StrEnum]) -> ColumnElement[int]:
    return case({value: position for position, value in enumerate(values)}, value=column)


# The enum lists severities from critical to low; higher rank = more severe.
SORT_COLUMNS: dict[str, Any] = {
    "created_at": QualityIssue.created_at,
    "severity": _rank(QualityIssue.severity, list(reversed(Severity))),
    "rule_code": QualityIssue.rule_code,
    "status": _rank(QualityIssue.status, list(IssueStatus)),
    "entity_id": QualityIssue.entity_id,
}


@dataclass(frozen=True, slots=True)
class IssueFilter:
    dataset_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    rule_codes: list[str] = field(default_factory=list)
    severities: list[Severity] = field(default_factory=list)
    statuses: list[IssueStatus] = field(default_factory=list)
    entity_types: list[EntityType] = field(default_factory=list)
    category: RuleCategory | None = None
    assigned_to: uuid.UUID | None = None
    blocking: bool | None = None
    search: str | None = None


def _conditions(session: Session, user: User, wanted: IssueFilter) -> list[ColumnElement[bool]]:
    result = run_scope(session, user, QualityIssue.run_id, wanted.dataset_id, wanted.run_id)
    for column, values in (
        (QualityIssue.rule_code, wanted.rule_codes),
        (QualityIssue.severity, wanted.severities),
        (QualityIssue.status, wanted.statuses),
        (QualityIssue.entity_type, wanted.entity_types),
    ):
        if values:
            result.append(column.in_(values))
    if wanted.category is not None:
        result.append(QualityIssue.category == wanted.category)
    if wanted.assigned_to is not None:
        result.append(QualityIssue.assigned_to == wanted.assigned_to)
    if wanted.blocking is not None:
        result.append(QualityIssue.blocking.is_(wanted.blocking))
    if wanted.search:
        columns = (QualityIssue.rule_code, QualityIssue.entity_id, QualityIssue.description)
        result.append(or_(*(contains(c, wanted.search) for c in columns)))
    return result


def _issue_rows() -> Select[QualityIssue, int, str]:
    return (
        select(QualityIssue, DatasetSnapshot.version, QualityRule.name_de)
        .join(DatasetSnapshot, DatasetSnapshot.id == QualityIssue.snapshot_id)
        .join(QualityRule, QualityRule.rule_code == QualityIssue.rule_code)
    )


def _issue_out(
    issue: QualityIssue, snapshot_version: int, rule_name: str, users: dict[uuid.UUID, UserRef]
) -> IssueOut:
    return IssueOut(
        id=issue.id,
        run_id=issue.run_id,
        dataset_id=issue.dataset_id,
        snapshot_id=issue.snapshot_id,
        snapshot_version=snapshot_version,
        rule_code=issue.rule_code,
        rule_name=rule_name,
        category=issue.category,
        entity_type=issue.entity_type,
        entity_id=issue.entity_id,
        field=issue.field,
        severity=issue.severity,
        blocking=issue.blocking,
        status=issue.status,
        description=issue.description,
        proposed_action=issue.proposed_action,
        assigned_to=users.get(issue.assigned_to) if issue.assigned_to else None,
        created_at=issue.created_at,
        reviewed_at=issue.reviewed_at,
        resolved_at=issue.resolved_at,
    )


def list_issues(
    session: Session,
    user: User,
    wanted: IssueFilter,
    *,
    sort: IssueSort,
    order: SortOrder,
    page: int,
    page_size: int,
) -> Page[IssueOut]:
    conditions = _conditions(session, user, wanted)
    total = session.scalar(select(func.count()).select_from(QualityIssue).where(*conditions)) or 0
    column = SORT_COLUMNS[sort]
    rows = session.execute(
        _issue_rows()
        .where(*conditions)
        .order_by(
            column.desc() if order == "desc" else column.asc(),
            QualityIssue.rule_code,
            QualityIssue.entity_id,
            QualityIssue.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    users = user_refs(session, (issue.assigned_to for issue, _, _ in rows))
    items = [_issue_out(issue, version, name, users) for issue, version, name in rows]
    return Page(items=items, total=total, page=page, page_size=page_size)


def get_issue(session: Session, user: User, issue_id: uuid.UUID) -> IssueDetail:
    return issue_detail(session, user, access.get_issue(session, user, issue_id))


def issue_detail(session: Session, user: User, issue: QualityIssue) -> IssueDetail:
    _, snapshot_version, rule_name = session.execute(_issue_rows().where(QualityIssue.id == issue.id)).one()
    comments = session.scalars(
        select(IssueComment)
        .where(IssueComment.issue_id == issue.id)
        .order_by(IssueComment.created_at, IssueComment.id)
    ).all()
    decisions = list_decisions(session, "issue", issue.id)
    proposals = session.scalars(
        select(CorrectionProposal)
        .where(CorrectionProposal.issue_id == issue.id)
        .order_by(CorrectionProposal.created_at, CorrectionProposal.id)
    ).all()
    users = user_refs(
        session,
        [
            issue.assigned_to,
            *(c.author_id for c in comments),
            *(d.decided_by for d in decisions),
            *(p.proposed_by for p in proposals),
        ],
    )
    rule = session.scalars(select(QualityRule).where(QualityRule.rule_code == issue.rule_code)).one()
    record = get_record(session, issue.snapshot_id, issue.entity_type, issue.entity_id)
    targets = allowed_issue_targets(issue.status, ROLE_PERMISSIONS[user.role])
    # Both restrictions repeat what transition_issue refuses.
    if any(p.status is ProposalStatus.APPROVED for p in proposals):
        targets = [t for t in targets if t is not IssueStatus.RESOLVED]
    if any(p.status is ProposalStatus.PROPOSED for p in proposals):
        targets = [t for t in targets if t in OPEN_STATUSES]
    latest = latest_snapshot(session, issue.dataset_id)
    latest_version = latest.version if latest else snapshot_version
    return IssueDetail(
        **_issue_out(issue, snapshot_version, rule_name, users).model_dump(),
        latest_snapshot_version=latest_version,
        evidence=issue.evidence,
        rule_version=issue.rule_version.version,
        rule_configuration=issue.rule_version.configuration,
        remediation_guidance=rule.remediation_guidance,
        record=None if record is None else visible_record(issue.entity_type, record, unmask=False),
        comments=[
            CommentOut(id=c.id, author=users[c.author_id], body=c.body, created_at=c.created_at)
            for c in comments
        ],
        decisions=[decision_out(d, users) for d in decisions],
        proposals=[
            proposal_out(user, p, issue.status, snapshot_version, latest_version, users) for p in proposals
        ],
        timeline=timeline_entries(session, _events(session, issue, proposals)),
        allowed_transitions=targets,
        assignees=_assignees(session, issue) if has_permission(user.role, Permission.ISSUE_EDIT) else [],
        previous_decision=_previous_decision(session, issue),
    )


def list_decisions(session: Session, subject_type: str, subject_id: uuid.UUID) -> Sequence[ReviewDecision]:
    return session.scalars(
        select(ReviewDecision)
        .where(ReviewDecision.subject_type == subject_type, ReviewDecision.subject_id == subject_id)
        .order_by(ReviewDecision.created_at, ReviewDecision.id)
    ).all()


def decision_out(decision: ReviewDecision, users: dict[uuid.UUID, UserRef]) -> DecisionOut:
    return DecisionOut(
        id=decision.id,
        from_status=decision.from_status,
        to_status=decision.to_status,
        comment=decision.comment,
        decided_by=users[decision.decided_by],
        created_at=decision.created_at,
    )


def proposal_out(
    user: User,
    proposal: CorrectionProposal,
    issue_status: IssueStatus | None,
    snapshot_version: int,
    latest_version: int,
    users: dict[uuid.UUID, UserRef],
) -> ProposalOut:
    """`issue_status` is None for a change of a record without a finding."""
    hide = proposal.field in pii_fields(proposal.entity_type) and not has_permission(
        user.role, Permission.PII_READ
    )
    decides = has_permission(user.role, Permission.ISSUE_DECIDE) and proposal.proposed_by != user.id
    can_decide = (
        decides
        and proposal.status is ProposalStatus.PROPOSED
        and issue_status in (None, IssueStatus.IN_REVIEW, IssueStatus.APPROVED)
    )
    return ProposalOut(
        id=proposal.id,
        issue_id=proposal.issue_id,
        snapshot_id=proposal.snapshot_id,
        snapshot_version=snapshot_version,
        entity_type=proposal.entity_type,
        entity_id=proposal.entity_id,
        field=proposal.field,
        old_value=mask_value(proposal.old_value) if hide else proposal.old_value,
        new_value=mask_value(proposal.new_value) if hide else proposal.new_value,
        reason=proposal.reason,
        status=proposal.status,
        proposed_by=users[proposal.proposed_by],
        created_at=proposal.created_at,
        applied_snapshot_id=proposal.applied_snapshot_id,
        can_decide=can_decide,
        can_approve=can_decide and snapshot_version == latest_version,
        # With a finding, the approval is taken back by reopening the finding.
        can_revoke=decides and proposal.status is ProposalStatus.APPROVED and issue_status is None,
    )


def _events(
    session: Session, issue: QualityIssue, proposals: Sequence[CorrectionProposal]
) -> Sequence[AuditEvent]:
    return session.scalars(
        select(AuditEvent)
        .where(
            or_(
                (AuditEvent.object_type == "issue") & (AuditEvent.object_id == str(issue.id)),
                (AuditEvent.object_type == "proposal")
                & AuditEvent.object_id.in_([str(p.id) for p in proposals]),
            )
        )
        .order_by(AuditEvent.id)
    ).all()


def _previous_decision(session: Session, issue: QualityIssue) -> PreviousDecision | None:
    this_run = select(AssessmentRun.created_at).where(AssessmentRun.id == issue.run_id).scalar_subquery()
    row = session.execute(
        select(QualityIssue, DatasetSnapshot.version)
        .join(AssessmentRun, AssessmentRun.id == QualityIssue.run_id)
        .join(DatasetSnapshot, DatasetSnapshot.id == QualityIssue.snapshot_id)
        .where(
            QualityIssue.dataset_id == issue.dataset_id,
            QualityIssue.fingerprint == issue.fingerprint,
            QualityIssue.status.not_in(OPEN_STATUSES),
            AssessmentRun.status == RunStatus.COMPLETED,
            AssessmentRun.created_at < this_run,
        )
        .order_by(AssessmentRun.created_at.desc(), AssessmentRun.id)
        .limit(1)
    ).first()
    if row is None:
        return None
    previous, version = row
    return PreviousDecision(
        issue_id=previous.id,
        snapshot_version=version,
        status=previous.status,
        reviewed_at=previous.reviewed_at,
    )


# --- changes ---------------------------------------------------------------------------------------


def lock_issue(session: Session, user: User, issue_id: uuid.UUID) -> QualityIssue:
    """Resolve the issue for `user` and lock its row, so that decisions are made one after another."""
    issue = access.get_issue(session, user, issue_id)
    session.refresh(issue, with_for_update=True)
    return issue


def change_status(
    session: Session, user: User, issue: QualityIssue, target: IssueStatus, comment: str = "", **details: Any
) -> None:
    """Set the status and log it. The caller has checked that the change is allowed."""
    previous = issue.status
    now = utcnow()
    issue.status = target
    if target in OPEN_STATUSES:
        issue.reviewed_at = None
        issue.resolved_at = None
    elif target is IssueStatus.RESOLVED:
        issue.resolved_at = now
    else:
        issue.reviewed_at = now
    session.add(
        ReviewDecision(
            subject_type="issue",
            subject_id=issue.id,
            from_status=previous.value,
            to_status=target.value,
            comment=comment,
            decided_by=user.id,
        )
    )
    audit.record(
        session,
        user,
        "issue.status_changed",
        "issue",
        issue.id,
        dataset_id=issue.dataset_id,
        from_status=previous.value,
        to_status=target.value,
        **details,
    )


def transition_issue(
    session: Session, user: User, issue_id: uuid.UUID, payload: IssueTransition
) -> IssueDetail:
    issue = lock_issue(session, user, issue_id)
    target, comment = payload.status, payload.comment.strip()
    needed = ISSUE_TRANSITIONS.get((issue.status, target))
    if needed is None:
        raise ConflictError(
            "Dieser Statuswechsel ist nicht möglich.",
            code="invalid_transition",
            details={"from": issue.status.value, "to": target.value},
        )
    if not has_permission(user.role, needed):
        raise ForbiddenError("Ihre Rolle erlaubt diesen Statuswechsel nicht.")
    if target in ISSUE_COMMENT_REQUIRED and not comment:
        raise ValidationFailedError("Bitte begründen Sie diese Entscheidung.", code="comment_required")

    if target not in OPEN_STATUSES and _proposals(session, issue, ProposalStatus.PROPOSED):
        raise ConflictError(
            "Zu diesem Befund gibt es noch einen Vorschlag ohne Entscheidung. "
            "Bitte lassen Sie zuerst den Vorschlag freigeben oder ablehnen.",
            code="proposal_pending",
        )
    approved = _proposals(session, issue, ProposalStatus.APPROVED)
    details: dict[str, Any] = {}
    if target is IssueStatus.APPROVED and not approved and not comment:
        raise ValidationFailedError(
            "Ohne freigegebenen Korrekturvorschlag ist eine Begründung für die manuelle Korrektur nötig.",
            code="comment_required",
        )
    if target is IssueStatus.RESOLVED and approved:
        raise ConflictError(
            "Für diesen Befund gibt es eine freigegebene Korrektur. "
            "Er wird erledigt, sobald die Korrekturen angewendet werden.",
            code="correction_pending",
        )
    if issue.status is IssueStatus.APPROVED and target is IssueStatus.IN_REVIEW and approved:
        # The approval is taken back, so its correction must not be applied any more.
        for proposal in approved:
            _reopen_proposal(session, user, proposal, comment)
        details["withdrawn_approvals"] = len(approved)
    change_status(session, user, issue, target, comment, **details)
    session.commit()
    return issue_detail(session, user, issue)


def _proposals(session: Session, issue: QualityIssue, status: ProposalStatus) -> Sequence[CorrectionProposal]:
    return session.scalars(
        select(CorrectionProposal).where(
            CorrectionProposal.issue_id == issue.id, CorrectionProposal.status == status
        )
    ).all()


def _reopen_proposal(session: Session, user: User, proposal: CorrectionProposal, comment: str) -> None:
    proposal.status = ProposalStatus.PROPOSED
    session.add(
        ReviewDecision(
            subject_type="proposal",
            subject_id=proposal.id,
            from_status=ProposalStatus.APPROVED.value,
            to_status=ProposalStatus.PROPOSED.value,
            comment=comment,
            decided_by=user.id,
        )
    )


def assign_issue(session: Session, user: User, issue_id: uuid.UUID, payload: IssueAssign) -> IssueDetail:
    issue = lock_issue(session, user, issue_id)
    if payload.user_id and payload.user_id not in {person.id for person in _assignees(session, issue)}:
        raise ValidationFailedError(
            "Diese Person kann den Befund nicht bearbeiten. "
            "Sie braucht ein aktives Konto, eine passende Rolle und Zugriff auf den Datensatz.",
            code="invalid_assignee",
        )
    if payload.user_id != issue.assigned_to:
        issue.assigned_to = payload.user_id
        audit.record(
            session,
            user,
            "issue.assigned",
            "issue",
            issue.id,
            dataset_id=issue.dataset_id,
            assigned_to=str(payload.user_id) if payload.user_id else None,
        )
    session.commit()
    return issue_detail(session, user, issue)


def _assignees(session: Session, issue: QualityIssue) -> list[UserRef]:
    """Active people who may edit findings and see this data set."""
    shared = select(DatasetAccess.user_id).where(DatasetAccess.dataset_id == issue.dataset_id)
    owner = select(Dataset.owner_id).where(Dataset.id == issue.dataset_id)
    editors = roles_with(Permission.ISSUE_EDIT)
    people = session.scalars(
        select(User)
        .where(
            User.is_active.is_(True),
            User.role.in_(editors),
            or_(
                User.role.in_(editors & roles_with(Permission.DATASET_READ_ALL)),
                User.id.in_(shared),
                User.id.in_(owner),
            ),
        )
        .order_by(User.display_name, User.id)
    )
    return [UserRef(id=person.id, display_name=person.display_name) for person in people]


def add_comment(session: Session, user: User, issue_id: uuid.UUID, payload: CommentCreate) -> IssueDetail:
    issue = access.get_issue(session, user, issue_id)
    body = payload.body.strip()
    if not body:
        raise ValidationFailedError("Der Kommentar ist leer.")
    session.add(IssueComment(issue_id=issue.id, author_id=user.id, body=body))
    audit.record(session, user, "issue.commented", "issue", issue.id, dataset_id=issue.dataset_id)
    session.commit()
    return issue_detail(session, user, issue)
