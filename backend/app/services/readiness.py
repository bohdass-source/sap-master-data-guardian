"""Readiness as it stands today: the stored run combined with the current review decisions."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.domain.enums import (
    DuplicateStatus,
    EntityType,
    IssueStatus,
    ReadinessStatus,
    RunStatus,
)
from app.migration.readiness import DUPLICATE_RULE, IssueState, basis_of, compute_readiness
from app.models import AssessmentRun, DuplicateCandidate, QualityIssue, ReviewDecision, User
from app.repositories import access
from app.schemas.assessments import ReadinessOverview, ReadinessResult, ReviewProgress, RunMetrics
from app.schemas.profiles import ProfileConfig
from app.services.assessments import assessment_out, latest_completed_run, readiness_status_of

READINESS_DISCLAIMER_DE = (
    "Die Bewertung beruht auf den Regeln, Grenzwerten und Gewichten dieser Anwendung und des gewählten "
    "Profils. Sie ist keine Zertifizierung und keine Freigabe durch SAP und garantiert keine erfolgreiche "
    "Migration. Auch bei „bereit für die technische Prüfung“ müssen Fachleute Zielsystem, Customizing und "
    "Migrationsobjekte prüfen."
)

_OPEN_ISSUES = (IssueStatus.OPEN, IssueStatus.IN_REVIEW)
_OPEN_DUPLICATES = (DuplicateStatus.NEW, DuplicateStatus.IN_REVIEW)


def after_review(session: Session, run: AssessmentRun) -> tuple[ReadinessResult, ReviewProgress]:
    """Recalculate a completed run with the current decisions. Nothing is stored."""
    if run.metrics is None or run.readiness is None:
        raise ConflictError("Für diese Prüfung liegt noch kein Ergebnis vor.", code="run_not_completed")
    statuses = session.scalars(select(QualityIssue.status).where(QualityIssue.run_id == run.id)).all()
    candidates = session.execute(
        select(
            DuplicateCandidate.id,
            DuplicateCandidate.entity_type,
            DuplicateCandidate.key_a,
            DuplicateCandidate.key_b,
            DuplicateCandidate.status,
        ).where(DuplicateCandidate.run_id == run.id)
    ).all()
    result = compute_readiness(
        ProfileConfig.model_validate(run.profile_configuration),
        RunMetrics.model_validate(run.metrics),
        basis_of(ReadinessResult.model_validate(run.readiness)),
        list(issue_states(session, run.id).values()),
    )
    open_issues = sum(status in _OPEN_ISSUES for status in statuses)
    return result, ReviewProgress(
        issues_total=len(statuses),
        issues_open=open_issues,
        issues_decided=len(statuses) - open_issues,
        duplicates_total=len(candidates),
        duplicates_open=sum(row.status in _OPEN_DUPLICATES for row in candidates),
    )


def issue_states(session: Session, run_id: uuid.UUID) -> dict[uuid.UUID, IssueState]:
    """Findings of a run with the current decisions. Score, reports and exports all read them here."""
    issues = session.execute(
        select(
            QualityIssue.id,
            QualityIssue.rule_code,
            QualityIssue.category,
            QualityIssue.entity_type,
            QualityIssue.entity_id,
            QualityIssue.blocking,
            QualityIssue.field,
            QualityIssue.status,
            QualityIssue.evidence["reason"].astext,
            QualityIssue.evidence["other_record"].astext,
        ).where(QualityIssue.run_id == run_id)
    ).all()
    excluded = _excluded_pairs(session, run_id)

    states = {}
    for (
        issue_id,
        rule_code,
        category,
        entity_type,
        entity_id,
        blocking,
        field,
        status,
        reason,
        other,
    ) in issues:
        is_pair = rule_code == DUPLICATE_RULE
        if is_pair and (entity_type, entity_id, other) in excluded:
            # The decision about the pair also settles the finding that reports it.
            status = IssueStatus.FALSE_POSITIVE
        states[issue_id] = IssueState(
            rule_code=rule_code,
            category=category,
            entity_type=entity_type,
            entity_id=entity_id,
            blocking=blocking,
            field=field,
            status=status,
            blank=reason == "blank",
            other_record=other if is_pair else None,
        )
    return states


def _excluded_pairs(session: Session, run_id: uuid.UUID) -> set[tuple[EntityType, str, str]]:
    """Pairs a reviewer ruled out. "Resolved" hides the decision, so it is read from the log."""
    closed_as_different = select(ReviewDecision.subject_id).where(
        ReviewDecision.subject_type == "duplicate",
        ReviewDecision.from_status == DuplicateStatus.NOT_DUPLICATE.value,
        ReviewDecision.to_status == DuplicateStatus.RESOLVED.value,
    )
    rows = session.execute(
        select(DuplicateCandidate.entity_type, DuplicateCandidate.key_a, DuplicateCandidate.key_b).where(
            DuplicateCandidate.run_id == run_id,
            (DuplicateCandidate.status == DuplicateStatus.NOT_DUPLICATE)
            | (
                (DuplicateCandidate.status == DuplicateStatus.RESOLVED)
                & DuplicateCandidate.id.in_(closed_as_different)
            ),
        )
    )
    return {(entity_type, key_a, key_b) for entity_type, key_a, key_b in rows}


def readiness_overview(
    session: Session, user: User, dataset_id: uuid.UUID, run_id: uuid.UUID | None
) -> ReadinessOverview:
    """The given run, or the latest completed one of the data set."""
    dataset = access.get_dataset(session, user, dataset_id)
    if run_id is not None:
        run: AssessmentRun | None = access.get_run(session, user, run_id)
        if run is not None and run.dataset_id != dataset.id:
            raise NotFoundError("Die Prüfung wurde nicht gefunden.")
    else:
        run = latest_completed_run(session, dataset.id) or _latest_active_run(session, dataset.id)
    current, progress = None, None
    if run is not None and run.status is RunStatus.COMPLETED:
        current, progress = after_review(session, run)
    if current is not None:
        status = current.status
    else:
        status = readiness_status_of(run) if run else ReadinessStatus.NOT_ASSESSED
    return ReadinessOverview(
        assessment=assessment_out(session, run) if run else None,
        metrics=RunMetrics.model_validate(run.metrics) if run and run.metrics else None,
        at_assessment=ReadinessResult.model_validate(run.readiness) if run and run.readiness else None,
        after_review=current,
        review=progress,
        status=status,
        disclaimer_de=READINESS_DISCLAIMER_DE,
    )


def _latest_active_run(session: Session, dataset_id: uuid.UUID) -> AssessmentRun | None:
    return session.scalar(
        select(AssessmentRun)
        .where(
            AssessmentRun.dataset_id == dataset_id,
            AssessmentRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
        )
        .order_by(AssessmentRun.created_at.desc(), AssessmentRun.id)
        .limit(1)
    )
