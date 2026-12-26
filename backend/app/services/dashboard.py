"""Key figures of one data set. Every number comes from completed runs, nothing is estimated."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.enums import RunStatus, Severity
from app.models import AssessmentRun, Dataset, DatasetSnapshot, QualityIssue, User
from app.repositories import access
from app.schemas.assessments import DashboardOut, RunMetrics, TrendPoint
from app.services import assessments, readiness
from app.services.issues import OPEN_STATUSES

TREND_LENGTH = 20


def dashboard(session: Session, user: User, dataset_id: uuid.UUID | None) -> DashboardOut:
    if dataset_id is None:
        dataset_id = _most_recently_assessed(session, user)
    else:
        access.get_dataset(session, user, dataset_id)
    run = assessments.latest_completed_run(session, dataset_id) if dataset_id else None
    if run is None:
        return DashboardOut(
            dataset_id=dataset_id,
            assessment=None,
            metrics=None,
            readiness=None,
            review=None,
            critical_issues=None,
            trend=[],
        )
    current, progress = readiness.after_review(session, run)
    return DashboardOut(
        dataset_id=run.dataset_id,
        assessment=assessments.assessment_out(session, run),
        metrics=RunMetrics.model_validate(run.metrics) if run.metrics else None,
        readiness=current,
        review=progress,
        critical_issues=_open_critical_issues(session, run),
        trend=_trend(session, run.dataset_id),
    )


def _most_recently_assessed(session: Session, user: User) -> uuid.UUID | None:
    return session.scalar(
        select(AssessmentRun.dataset_id)
        .join(Dataset, Dataset.id == AssessmentRun.dataset_id)
        .where(access.dataset_filter(user), AssessmentRun.status == RunStatus.COMPLETED)
        .order_by(AssessmentRun.finished_at.desc().nulls_last(), AssessmentRun.id)
        .limit(1)
    )


def _open_critical_issues(session: Session, run: AssessmentRun) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(QualityIssue)
            .where(
                QualityIssue.run_id == run.id,
                QualityIssue.severity == Severity.CRITICAL,
                QualityIssue.status.in_(OPEN_STATUSES),
            )
        )
        or 0
    )


def _trend(session: Session, dataset_id: uuid.UUID) -> list[TrendPoint]:
    """The latest completed runs, oldest first."""
    rows = session.execute(
        select(
            AssessmentRun.id,
            AssessmentRun.snapshot_id,
            DatasetSnapshot.version,
            AssessmentRun.finished_at,
            AssessmentRun.score,
            AssessmentRun.metrics,
        )
        .join(DatasetSnapshot, DatasetSnapshot.id == AssessmentRun.snapshot_id)
        .where(
            AssessmentRun.dataset_id == dataset_id,
            AssessmentRun.status == RunStatus.COMPLETED,
            AssessmentRun.finished_at.is_not(None),
            AssessmentRun.metrics.is_not(None),
        )
        .order_by(AssessmentRun.finished_at.desc(), AssessmentRun.id)
        .limit(TREND_LENGTH)
    ).all()
    points = []
    for run_id, snapshot_id, version, finished_at, score, raw in reversed(rows):
        metrics = RunMetrics.model_validate(raw)
        points.append(
            TrendPoint(
                run_id=run_id,
                snapshot_id=snapshot_id,
                snapshot_version=version,
                finished_at=finished_at,
                score=score,
                issues_total=metrics.issues_total,
                blocking_issues=metrics.blocking_issues,
                completeness_percent=metrics.completeness_percent,
            )
        )
    return points
