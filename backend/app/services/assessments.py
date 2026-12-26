"""Assessment runs: request, execute, list.

A run never overwrites an earlier one. Its result (issues, candidates, metrics, readiness) is
written in one transaction, so a run is either complete or has no result at all.
"""

import logging
import time
import traceback
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from rq.timeouts import JobTimeoutException
from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app.core.clock import today_berlin, utcnow
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import NotFoundError
from app.domain.dataset_view import DatasetView
from app.domain.enums import ReadinessStatus, RunStatus
from app.duplicate_detection.engine import DuplicateResult, find_duplicates
from app.duplicate_detection.semantic import load_semantic_matcher
from app.migration.readiness import (
    DUPLICATE_RULE,
    build_basis,
    build_metrics,
    compute_readiness,
    is_blocking,
    issue_states,
)
from app.models import (
    AssessmentRun,
    AuditEvent,
    Dataset,
    DatasetSnapshot,
    DuplicateCandidate,
    MigrationProfile,
    QualityIssue,
    QualityRule,
    RuleVersion,
    User,
)
from app.quality.engine import RuleConfigurationError, run_rules
from app.quality.registry import RULES, validate_config
from app.quality.rules.uniqueness import DuplicateConfig
from app.quality.types import ActiveRule, RuleResult
from app.repositories import access
from app.repositories.snapshots import load_view
from app.schemas.assessments import (
    AssessmentCreate,
    AssessmentDetail,
    AssessmentOut,
    ReadinessResult,
    RunMetrics,
)
from app.schemas.common import Page
from app.schemas.profiles import ProfileConfig
from app.services import audit
from app.services.refs import user_refs

log = logging.getLogger(__name__)

# A run whose worker died is started again, but not forever.
MAX_ATTEMPTS = 3
_STALE_GRACE = timedelta(minutes=2)


class AssessmentError(Exception):
    """The run cannot be completed. The message is German and safe to show."""


# --- Request --------------------------------------------------------------------------------------


def request_assessment(session: Session, user: User, payload: AssessmentCreate) -> AssessmentRun:
    """Create a queued run and hand it to the worker (or execute it here with JOB_MODE=inline)."""
    snapshot = access.get_snapshot(session, user, payload.snapshot_id)
    profile = session.get(MigrationProfile, payload.profile_id)
    if profile is None:
        raise NotFoundError("Das Migrationsprofil wurde nicht gefunden.")
    run = AssessmentRun(
        dataset_id=snapshot.dataset_id,
        snapshot_id=snapshot.id,
        profile_id=profile.id,
        profile_code=profile.code,
        profile_configuration=ProfileConfig.model_validate(profile.configuration).model_dump(mode="json"),
        as_of_date=payload.as_of_date or today_berlin(),
        status=RunStatus.QUEUED,
        requested_by=user.id,
    )
    session.add(run)
    session.flush()
    audit.record(
        session,
        user,
        "assessment.requested",
        "assessment",
        run.id,
        dataset_id=run.dataset_id,
        snapshot_version=snapshot.version,
        profile_code=profile.code,
        as_of_date=run.as_of_date.isoformat(),
    )
    session.commit()
    if get_settings().job_mode == "inline":
        execute_run(run.id)
    else:
        _enqueue(run.id)
    session.refresh(run)
    return run


def _enqueue(run_id: uuid.UUID) -> None:
    from app.workers.queue import QueueUnavailableError, enqueue_assessment

    try:
        enqueue_assessment(run_id)
    except QueueUnavailableError as exc:
        # The run is stored as queued; the worker picks it up from the database.
        log.warning("queue unavailable, run %s stays queued: %s", run_id, exc)


# --- Execute --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Input:
    view: DatasetView
    rules: list[ActiveRule]
    version_ids: dict[str, uuid.UUID]
    profile: ProfileConfig


def execute_run(run_id: uuid.UUID) -> None:
    """Execute a queued run. Calling it again, or in two processes at once, has no further effect."""
    started_at = _claim(run_id)
    if started_at is None:
        log.info("run %s is not queued, nothing to do", run_id)
        return
    clock = time.perf_counter()
    try:
        with session_scope() as session:
            run = session.get_one(AssessmentRun, run_id)
            inputs = _load_input(session, run)
        duplicates = _duplicates(inputs)
        results = run_rules(inputs.view, inputs.rules, inputs.profile, run.as_of_date, duplicates.pairs)
        duration_ms = round((time.perf_counter() - clock) * 1000)
        with session_scope() as session:
            _store(session, run, started_at, inputs, duplicates, results, duration_ms)
    except Exception as exc:
        _log_failure(run_id, exc)
        _mark_failed(run_id, started_at, _public_message(exc))


def _claim(run_id: uuid.UUID) -> datetime | None:
    """Atomic queued -> running. The start time identifies this attempt in later updates."""
    started_at = utcnow()
    with session_scope() as session:
        claimed = session.scalar(
            update(AssessmentRun)
            .where(AssessmentRun.id == run_id, AssessmentRun.status == RunStatus.QUEUED)
            .values(status=RunStatus.RUNNING, started_at=started_at)
            .returning(AssessmentRun.id)
        )
    return started_at if claimed else None


def _load_input(session: Session, run: AssessmentRun) -> _Input:
    deleted = session.scalar(
        select(Dataset.id).where(Dataset.id == run.dataset_id, Dataset.deleted_at.is_not(None))
    )
    if deleted:
        raise AssessmentError("Der Datensatz wurde inzwischen gelöscht.")
    rows = session.execute(
        select(QualityRule.rule_code, RuleVersion)
        .join(
            RuleVersion,
            (RuleVersion.rule_id == QualityRule.id) & (RuleVersion.version == QualityRule.current_version),
        )
        .where(QualityRule.enabled, QualityRule.rule_code.in_(RULES))
        .order_by(QualityRule.rule_code)
    ).all()
    if not rows:
        raise AssessmentError("Es ist keine Qualitätsregel aktiv.")
    return _Input(
        view=load_view(session, run.snapshot_id),
        rules=[ActiveRule(RULES[code], v.severity, v.configuration) for code, v in rows],
        version_ids={code: v.id for code, v in rows},
        profile=ProfileConfig.model_validate(run.profile_configuration),
    )


def _duplicates(inputs: _Input) -> DuplicateResult:
    rule = next((r for r in inputs.rules if r.definition.code == DUPLICATE_RULE), None)
    if rule is None:
        return DuplicateResult(
            (), (f"Regel {DUPLICATE_RULE} ist deaktiviert, es wurden keine Dubletten gesucht.",)
        )
    try:
        configuration = validate_config(DUPLICATE_RULE, rule.config)
    except ValueError as exc:
        raise RuleConfigurationError(
            f"Die Konfiguration der Regel {DUPLICATE_RULE} ist ungültig: {exc}"
        ) from exc
    matcher, note = load_semantic_matcher(get_settings())
    result = find_duplicates(
        inputs.view, DuplicateConfig.model_validate(configuration).options(), semantic=matcher
    )
    return DuplicateResult(result.pairs, (*result.notes, note)) if note else result


def _store(
    session: Session,
    run: AssessmentRun,
    started_at: datetime,
    inputs: _Input,
    duplicates: DuplicateResult,
    results: Sequence[RuleResult],
    duration_ms: int,
) -> None:
    profile = inputs.profile
    metrics = build_metrics(
        inputs.view, results, profile, duplicates.pairs, notes=duplicates.notes, duration_ms=duration_ms
    )
    readiness = compute_readiness(
        profile,
        metrics,
        build_basis(inputs.view, inputs.rules, profile),
        issue_states(results, profile),
    )
    stored = _finish(
        session,
        run.id,
        started_at,
        status=RunStatus.COMPLETED,
        metrics=metrics.model_dump(mode="json"),
        readiness=readiness.model_dump(mode="json"),
        score=readiness.score,
        readiness_status=readiness.status,
    )
    if not stored:
        log.warning("run %s was taken over or removed meanwhile, result discarded", run.id)
        return
    scope = {"run_id": run.id, "dataset_id": run.dataset_id, "snapshot_id": run.snapshot_id}
    issues = [scope | row for row in _issue_rows(inputs, results)]
    if issues:
        session.execute(insert(QualityIssue), issues)
    if duplicates.pairs:
        session.execute(
            insert(DuplicateCandidate),
            [
                scope
                | {
                    "entity_type": pair.entity_type,
                    "key_a": pair.key_a,
                    "key_b": pair.key_b,
                    "score": pair.score,
                    "method": pair.method,
                    "components": list(pair.components),
                    "blocking_keys": list(pair.blocking_keys),
                }
                for pair in duplicates.pairs
            ],
        )
    audit.record(
        session,
        None,
        "assessment.completed",
        "assessment",
        run.id,
        dataset_id=run.dataset_id,
        issues=metrics.issues_total,
        blocking_issues=metrics.blocking_issues,
        score=readiness.score,
        readiness_status=readiness.status.value,
    )


def _issue_rows(inputs: _Input, results: Sequence[RuleResult]) -> list[dict[str, Any]]:
    rows = []
    for result in results:
        definition, severity = result.rule.definition, result.rule.severity
        blocking = is_blocking(definition.code, severity, inputs.profile)
        rows += [
            {
                "rule_version_id": inputs.version_ids[definition.code],
                "rule_code": definition.code,
                "category": definition.category,
                "entity_type": finding.entity_type,
                "entity_id": finding.entity_id,
                "field": finding.field,
                "severity": severity,
                "blocking": blocking,
                "description": finding.description,
                "evidence": finding.evidence,
                "proposed_action": finding.proposed_action or definition.remediation_guidance,
                "fingerprint": finding.fingerprint(definition.code),
            }
            for finding in result.findings
        ]
    return rows


def _finish(session: Session, run_id: uuid.UUID, started_at: datetime, **values: Any) -> bool:
    """Leave "running", but only for the attempt that `started_at` belongs to."""
    return (
        session.scalar(
            update(AssessmentRun)
            .where(
                AssessmentRun.id == run_id,
                AssessmentRun.status == RunStatus.RUNNING,
                AssessmentRun.started_at == started_at,
            )
            .values(finished_at=utcnow(), **values)
            .returning(AssessmentRun.id)
        )
        is not None
    )


def _mark_failed(run_id: uuid.UUID, started_at: datetime, message: str) -> None:
    with session_scope() as session:
        if _finish(session, run_id, started_at, status=RunStatus.FAILED, error_message=message):
            _audit_failure(session, run_id, "error", will_retry=False)


def _audit_failure(session: Session, run_id: uuid.UUID, reason: str, *, will_retry: bool) -> None:
    dataset_id = session.scalar(select(AssessmentRun.dataset_id).where(AssessmentRun.id == run_id))
    audit.record(
        session,
        None,
        "assessment.failed",
        "assessment",
        run_id,
        dataset_id=dataset_id,
        reason=reason,
        will_retry=will_retry,
    )


def _public_message(exc: Exception) -> str:
    if isinstance(exc, (AssessmentError, RuleConfigurationError)):
        return str(exc)
    if isinstance(exc, JobTimeoutException):
        return "Die Prüfung hat das Zeitlimit überschritten und wurde abgebrochen."
    return (
        "Die Prüfung wurde wegen eines internen Fehlers abgebrochen. Bitte erneut starten; tritt der "
        "Fehler wieder auf, hilft der Administration das Serverprotokoll weiter."
    )


def _log_failure(run_id: uuid.UUID, exc: Exception) -> None:
    """Type and code location only: messages of database errors may contain master data values."""
    frames = "".join(traceback.format_tb(exc.__traceback__))
    log.error("run %s failed: %s\n%s", run_id, type(exc).__name__, frames)


# --- Recovery (called by the worker) --------------------------------------------------------------


def recover_runs() -> list[uuid.UUID]:
    """Release runs whose worker disappeared and return all queued runs, oldest first."""
    cutoff = utcnow() - timedelta(seconds=get_settings().job_timeout_seconds) - _STALE_GRACE
    with session_scope() as session:
        stale = session.scalars(
            select(AssessmentRun)
            .where(AssessmentRun.status == RunStatus.RUNNING, AssessmentRun.started_at < cutoff)
            .order_by(AssessmentRun.created_at)
            .with_for_update(skip_locked=True)
        ).all()
        for run in stale:
            _release(session, run)
        session.flush()
        return list(
            session.scalars(
                select(AssessmentRun.id)
                .where(AssessmentRun.status == RunStatus.QUEUED)
                .order_by(AssessmentRun.created_at, AssessmentRun.id)
            )
        )


def _release(session: Session, run: AssessmentRun) -> None:
    # Every lost attempt leaves one audit event, so no extra counter column is needed.
    lost = session.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.object_type == "assessment",
            AuditEvent.object_id == str(run.id),
            AuditEvent.action == "assessment.failed",
        )
    )
    will_retry = (lost or 0) + 1 < MAX_ATTEMPTS
    if will_retry:
        run.status, run.started_at = RunStatus.QUEUED, None
    else:
        run.status, run.finished_at = RunStatus.FAILED, utcnow()
        run.error_message = (
            f"Die Prüfung wurde {MAX_ATTEMPTS}-mal unerwartet beendet und nicht erneut gestartet."
        )
    log.warning("run %s lost its worker, retry=%s", run.id, will_retry)
    _audit_failure(session, run.id, "worker_lost", will_retry=will_retry)


# --- Read -----------------------------------------------------------------------------------------


def latest_completed_run(
    session: Session, dataset_id: uuid.UUID, snapshot_id: uuid.UUID | None = None
) -> AssessmentRun | None:
    """No access check: callers resolve the data set first."""
    query = select(AssessmentRun).where(
        AssessmentRun.dataset_id == dataset_id, AssessmentRun.status == RunStatus.COMPLETED
    )
    if snapshot_id is not None:
        query = query.where(AssessmentRun.snapshot_id == snapshot_id)
    return session.scalar(
        query.order_by(AssessmentRun.finished_at.desc().nulls_last(), AssessmentRun.id).limit(1)
    )


def list_assessments(
    session: Session,
    user: User,
    *,
    dataset_id: uuid.UUID | None,
    snapshot_id: uuid.UUID | None,
    status: RunStatus | None,
    page: int,
    page_size: int,
) -> Page[AssessmentOut]:
    if dataset_id is not None:
        access.get_dataset(session, user, dataset_id)
    query = (
        select(AssessmentRun)
        .join(Dataset, Dataset.id == AssessmentRun.dataset_id)
        .where(access.dataset_filter(user))
    )
    if dataset_id is not None:
        query = query.where(AssessmentRun.dataset_id == dataset_id)
    if snapshot_id is not None:
        query = query.where(AssessmentRun.snapshot_id == snapshot_id)
    if status is not None:
        query = query.where(AssessmentRun.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    runs = session.scalars(
        query.order_by(AssessmentRun.created_at.desc(), AssessmentRun.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page(items=assessments_out(session, runs), total=total, page=page, page_size=page_size)


def assessments_out(session: Session, runs: Sequence[AssessmentRun]) -> list[AssessmentOut]:
    """Names and users are loaded with one query each, however many runs there are."""
    if not runs:
        return []
    names = {
        run_id: (dataset_name, version, profile_name)
        for run_id, dataset_name, version, profile_name in session.execute(
            select(AssessmentRun.id, Dataset.name, DatasetSnapshot.version, MigrationProfile.name_de)
            .join(Dataset, Dataset.id == AssessmentRun.dataset_id)
            .join(DatasetSnapshot, DatasetSnapshot.id == AssessmentRun.snapshot_id)
            .join(MigrationProfile, MigrationProfile.id == AssessmentRun.profile_id)
            .where(AssessmentRun.id.in_([r.id for r in runs]))
        )
    }
    users = user_refs(session, (r.requested_by for r in runs))
    result = []
    for run in runs:
        dataset_name, version, profile_name = names[run.id]
        metrics = run.metrics or {}
        result.append(
            AssessmentOut(
                id=run.id,
                dataset_id=run.dataset_id,
                dataset_name=dataset_name,
                snapshot_id=run.snapshot_id,
                snapshot_version=version,
                profile_id=run.profile_id,
                profile_code=run.profile_code,
                profile_name=profile_name,
                as_of_date=run.as_of_date,
                status=run.status,
                error_message=run.error_message,
                created_at=run.created_at,
                started_at=run.started_at,
                finished_at=run.finished_at,
                requested_by=users.get(run.requested_by) if run.requested_by else None,
                score=run.score,
                readiness_status=readiness_status_of(run),
                issues_total=metrics.get("issues_total"),
                blocking_issues=metrics.get("blocking_issues"),
            )
        )
    return result


def assessment_out(session: Session, run: AssessmentRun) -> AssessmentOut:
    return assessments_out(session, [run])[0]


def assessment_detail(session: Session, run: AssessmentRun) -> AssessmentDetail:
    return AssessmentDetail(
        **assessment_out(session, run).model_dump(),
        metrics=RunMetrics.model_validate(run.metrics) if run.metrics else None,
        readiness=ReadinessResult.model_validate(run.readiness) if run.readiness else None,
    )


def readiness_status_of(run: AssessmentRun) -> ReadinessStatus:
    if run.status in (RunStatus.QUEUED, RunStatus.RUNNING):
        return ReadinessStatus.IN_PROGRESS
    return run.readiness_status or ReadinessStatus.NOT_ASSESSED
