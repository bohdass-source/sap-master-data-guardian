"""Final removal of data after its retention period (used by `python -m app.cli purge`)."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.models import Dataset, DatasetSnapshot, Report, UserSession
from app.services import audit


@dataclass(frozen=True, slots=True)
class PurgeResult:
    datasets: int
    reports: int
    sessions: int
    executed: bool


def purge(session: Session, settings: Settings, *, older_than_days: int, execute: bool) -> PurgeResult:
    """Remove data sets that were deleted more than `older_than_days` ago with everything that
    belongs to them, reports beyond REPORT_RETENTION_DAYS and expired sessions.

    Audit events and review decisions stay: they are append-only. They name
    users, and a decision holds the reason as free text.
    """
    now = utcnow()
    datasets = session.scalars(
        select(Dataset)
        .where(Dataset.deleted_at < now - timedelta(days=older_than_days))
        .order_by(Dataset.id)
        .with_for_update()
    ).all()
    purged_ids = [d.id for d in datasets]
    # Reports of the purged data sets disappear with them and are not counted twice.
    reports = session.execute(
        select(Report.id, Report.dataset_id).where(
            Report.created_at < now - timedelta(days=settings.report_retention_days),
            Report.dataset_id.not_in(purged_ids),
        )
    ).all()
    expired = UserSession.expires_at <= now
    sessions = session.scalar(select(func.count()).select_from(UserSession).where(expired)) or 0
    result = PurgeResult(len(datasets), len(reports), sessions, executed=execute)
    if not execute:
        session.rollback()
        return result

    for dataset in datasets:
        # Snapshots first: afterwards no master data row refers to the staging rows any more.
        removed = session.execute(
            delete(DatasetSnapshot)
            .where(DatasetSnapshot.dataset_id == dataset.id)
            .returning(DatasetSnapshot.id)
        ).all()
        audit.record(
            session,
            None,
            "dataset.purged",
            "dataset",
            dataset.id,
            dataset_id=dataset.id,
            snapshots=len(removed),
        )
        session.execute(delete(Dataset).where(Dataset.id == dataset.id))
    for report in reports:
        audit.record(
            session,
            None,
            "report.deleted",
            "report",
            report.id,
            dataset_id=report.dataset_id,
            reason="retention",
        )
    session.execute(delete(Report).where(Report.id.in_([r.id for r in reports])))
    session.execute(delete(UserSession).where(expired))
    session.commit()
    return result
