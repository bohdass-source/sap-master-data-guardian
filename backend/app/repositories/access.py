"""The only place that decides which data sets a user can see.

Every service resolves objects through these functions. An object the caller may not see
raises NotFoundError, exactly like one that does not exist.
"""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.domain.permissions import Permission, has_permission
from app.models import (
    AssessmentRun,
    Dataset,
    DatasetAccess,
    DatasetSnapshot,
    DuplicateCandidate,
    ImportJob,
    QualityIssue,
    Report,
    User,
)


def dataset_filter(user: User) -> ColumnElement[bool]:
    """WHERE condition on Dataset for everything `user` may see."""
    not_deleted = Dataset.deleted_at.is_(None)
    if has_permission(user.role, Permission.DATASET_READ_ALL):
        return not_deleted
    granted = select(DatasetAccess.dataset_id).where(DatasetAccess.user_id == user.id)
    return not_deleted & or_(Dataset.owner_id == user.id, Dataset.id.in_(granted))


def get_dataset(session: Session, user: User, dataset_id: uuid.UUID, *, lock: bool = False) -> Dataset:
    query = select(Dataset).where(Dataset.id == dataset_id, dataset_filter(user))
    if lock:
        query = query.with_for_update()
    dataset = session.scalar(query)
    if dataset is None:
        raise NotFoundError("Der Datensatz wurde nicht gefunden.")
    return dataset


def _get_child[T](session: Session, user: User, model: type[T], object_id: uuid.UUID, message: str) -> T:
    columns: Any = model
    found = session.scalar(
        select(model)
        .join(Dataset, Dataset.id == columns.dataset_id)
        .where(columns.id == object_id, dataset_filter(user))
    )
    if found is None:
        raise NotFoundError(message)
    return found


def get_snapshot(session: Session, user: User, snapshot_id: uuid.UUID) -> DatasetSnapshot:
    return _get_child(session, user, DatasetSnapshot, snapshot_id, "Die Datenversion wurde nicht gefunden.")


def get_import(session: Session, user: User, job_id: uuid.UUID) -> ImportJob:
    return _get_child(session, user, ImportJob, job_id, "Der Import wurde nicht gefunden.")


def get_run(session: Session, user: User, run_id: uuid.UUID) -> AssessmentRun:
    return _get_child(session, user, AssessmentRun, run_id, "Die Prüfung wurde nicht gefunden.")


def get_issue(session: Session, user: User, issue_id: uuid.UUID) -> QualityIssue:
    return _get_child(session, user, QualityIssue, issue_id, "Der Befund wurde nicht gefunden.")


def get_duplicate(session: Session, user: User, candidate_id: uuid.UUID) -> DuplicateCandidate:
    return _get_child(session, user, DuplicateCandidate, candidate_id, "Der Kandidat wurde nicht gefunden.")


def get_report(session: Session, user: User, report_id: uuid.UUID) -> Report:
    return _get_child(session, user, Report, report_id, "Der Bericht wurde nicht gefunden.")
