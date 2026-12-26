"""Assessment runs against PostgreSQL: result, history, failure, recovery, access."""

import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from app.core.clock import utcnow
from app.core.config import get_settings
from app.domain.enums import (
    DuplicateStatus,
    IssueStatus,
    ReadinessStatus,
    Role,
    RunStatus,
    SnapshotKind,
)
from app.domain.enums import EntityType as E
from app.models import (
    AssessmentRun,
    AuditEvent,
    Dataset,
    DatasetSnapshot,
    DuplicateCandidate,
    MappingProfile,
    MigrationProfile,
    QualityIssue,
    QualityRule,
    ReviewDecision,
    RuleVersion,
    User,
)
from app.quality.registry import RULES
from app.repositories.snapshots import create_snapshot
from app.schemas.assessments import AssessmentCreate
from app.services import assessments
from app.services.assessments import execute_run, recover_runs, request_assessment
from app.services.readiness import after_review
from app.services.reference_data import sync_reference_data
from app.workers import queue
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

AS_OF = date(2026, 1, 1)
START = date(2020, 1, 1)
ADDRESS = {
    "street": "Hauptstraße",
    "house_number": "5",
    "postal_code": "20095",
    "city": "Musterstadt",
    "country": "DE",
}
PERSON = {"partner_type": "PERSON", "first_name": "Thomas", "last_name": "Müller", **ADDRESS}
ACCOUNT = {"account_category": "01", "payment_terms": "Z1", "currency": "EUR"}
# One possible duplicate (BP1/BP2), one broken reference (CA2) and one overlapping contract (C2).
RECORDS: dict[E, list[dict[str, Any]]] = {
    E.BUSINESS_PARTNER: [
        PERSON | {"partner_number": "BP1"},
        PERSON | {"partner_number": "BP2", "last_name": "Mueller", "street": "Hauptstr."},
    ],
    E.CONTRACT_ACCOUNT: [
        ACCOUNT | {"account_number": "CA1", "partner_number": "BP1"},
        ACCOUNT | {"account_number": "CA2", "partner_number": "NOPE"},
    ],
    E.INSTALLATION: [{"installation_number": "I1", "division": "STROM", "valid_from": START}],
    E.CONTRACT: [
        {
            "contract_number": number,
            "account_number": account,
            "installation_number": "I1",
            "division": "STROM",
            "valid_from": start,
        }
        for number, account, start in (("C1", "CA1", START), ("C2", "CA2", date(2021, 1, 1)))
    ],
}


@pytest.fixture
def owner(db: Session, make_user: Callable[..., User]) -> User:
    sync_reference_data(db)
    return make_user(Role.SAP_CONSULTANT, "owner")


@pytest.fixture
def snapshot(db: Session, owner: User) -> DatasetSnapshot:
    dataset = Dataset(name="Testbestand", owner_id=owner.id)
    db.add(dataset)
    db.flush()
    created = create_snapshot(db, dataset, kind=SnapshotKind.IMPORT, created_by=owner, new_records=RECORDS)
    db.commit()
    return created


def profile_id(db: Session, code: str = "selected_master_data_transfer") -> uuid.UUID:
    return db.scalars(select(MigrationProfile.id).where(MigrationProfile.code == code)).one()


def payload(db: Session, snapshot: DatasetSnapshot, **changes: Any) -> AssessmentCreate:
    values = {"snapshot_id": snapshot.id, "profile_id": profile_id(db), "as_of_date": AS_OF}
    return AssessmentCreate.model_validate(values | changes)


def assess(db: Session, owner: User, snapshot: DatasetSnapshot) -> AssessmentRun:
    run = request_assessment(db, owner, payload(db, snapshot))
    assert run.status is RunStatus.COMPLETED, run.error_message
    return run


def queued_run(db: Session, owner: User, snapshot: DatasetSnapshot, **values: Any) -> AssessmentRun:
    """A run as the API leaves it behind for the worker."""
    run = AssessmentRun(
        dataset_id=snapshot.dataset_id,
        snapshot_id=snapshot.id,
        profile_id=profile_id(db),
        profile_code="selected_master_data_transfer",
        profile_configuration={},
        as_of_date=AS_OF,
        status=RunStatus.QUEUED,
        requested_by=owner.id,
        **values,
    )
    db.add(run)
    db.commit()
    return run


def issue_count(db: Session, run: AssessmentRun) -> int:
    return db.scalar(select(func.count()).select_from(QualityIssue).where(QualityIssue.run_id == run.id)) or 0


def actions(db: Session, run: AssessmentRun) -> list[str]:
    return list(
        db.scalars(
            select(AuditEvent.action).where(AuditEvent.object_id == str(run.id)).order_by(AuditEvent.id)
        )
    )


# --- result ---------------------------------------------------------------------------------------


def test_run_stores_the_complete_result(db: Session, owner: User, snapshot: DatasetSnapshot) -> None:
    run = assess(db, owner, snapshot)

    issues = db.scalars(select(QualityIssue).where(QualityIssue.run_id == run.id)).all()
    found = {(i.rule_code, i.entity_id, i.field) for i in issues}
    assert ("DQ-002", "BP1", None) in found
    assert ("DQ-003", "CA2", "partner_number") in found
    assert ("DQ-007", "C2", "valid_from") in found
    broken = next(i for i in issues if i.rule_code == "DQ-003")
    assert broken.blocking
    assert broken.status is IssueStatus.OPEN
    assert broken.rule_version.version == 1
    assert broken.evidence == {"reference": "NOPE", "reason": "not_found"}
    assert not next(i for i in issues if i.rule_code == "DQ-002").blocking

    [candidate] = db.scalars(select(DuplicateCandidate).where(DuplicateCandidate.run_id == run.id)).all()
    assert (candidate.key_a, candidate.key_b, candidate.status) == ("BP1", "BP2", DuplicateStatus.NEW)

    assert run.metrics is not None
    assert run.metrics["issues_total"] == len(issues)
    assert run.metrics["total_records"] == 7
    assert run.readiness is not None
    assert run.score == run.readiness["score"]
    assert run.readiness_status is ReadinessStatus.REQUIRES_REMEDIATION
    assert run.started_at is not None
    assert run.finished_at is not None
    assert run.finished_at >= run.started_at
    assert actions(db, run) == ["assessment.requested", "assessment.completed"]


def test_no_personal_value_in_issues_and_audit(db: Session, owner: User, snapshot: DatasetSnapshot) -> None:
    assess(db, owner, snapshot)
    texts = [f"{i.description}{i.evidence}" for i in db.scalars(select(QualityIssue))]
    texts += [str(e.details) for e in db.scalars(select(AuditEvent))]
    assert texts
    assert not [t for t in texts if "Müller" in t or "Mueller" in t or "Hauptst" in t]


def test_second_run_keeps_the_history_and_the_same_fingerprints(
    db: Session, owner: User, snapshot: DatasetSnapshot
) -> None:
    first = assess(db, owner, snapshot)
    before = (first.metrics, first.readiness, first.finished_at, issue_count(db, first))
    decided = db.scalars(select(QualityIssue).where(QualityIssue.run_id == first.id)).first()
    assert decided is not None
    decided.status = IssueStatus.WAIVED
    db.commit()

    second = assess(db, owner, snapshot)
    db.expire_all()
    first = db.get_one(AssessmentRun, first.id)
    assert second.id != first.id
    assert (first.metrics, first.readiness, first.finished_at, issue_count(db, first)) == before
    assert db.get_one(QualityIssue, decided.id).status is IssueStatus.WAIVED

    def fingerprints(run: AssessmentRun) -> set[str]:
        return set(db.scalars(select(QualityIssue.fingerprint).where(QualityIssue.run_id == run.id)))

    assert fingerprints(first) == fingerprints(second)
    states = set(db.scalars(select(QualityIssue.status).where(QualityIssue.run_id == second.id)))
    assert states == {IssueStatus.OPEN}  # earlier decisions are never applied automatically
    latest = assessments.latest_completed_run(db, snapshot.dataset_id)
    assert latest is not None
    assert latest.id == second.id


def test_stored_rule_version_and_activation_are_used(
    db: Session, owner: User, snapshot: DatasetSnapshot
) -> None:
    rules = {r.rule_code: r for r in db.scalars(select(QualityRule))}
    rules["DQ-002"].enabled = False
    changed = RuleVersion(rule_id=rules["DQ-007"].id, version=2, severity="critical", configuration={})
    db.add(changed)
    rules["DQ-007"].current_version = 2
    db.commit()

    run = assess(db, owner, snapshot)
    overlap = db.scalars(
        select(QualityIssue).where(QualityIssue.run_id == run.id, QualityIssue.rule_code == "DQ-007")
    ).one()
    assert (overlap.rule_version_id, overlap.severity.value, overlap.blocking) == (
        changed.id,
        "critical",
        True,
    )
    assert db.scalar(select(func.count()).select_from(DuplicateCandidate)) == 0
    assert run.metrics is not None
    assert "DQ-002 ist deaktiviert" in run.metrics["notes"][0]


def test_executing_a_finished_run_again_changes_nothing(
    db: Session, owner: User, snapshot: DatasetSnapshot
) -> None:
    run = assess(db, owner, snapshot)
    finished_at, amount = run.finished_at, issue_count(db, run)
    execute_run(run.id)
    execute_run(uuid.uuid4())  # unknown id, for example after a purge
    db.refresh(run)
    assert (run.finished_at, issue_count(db, run)) == (finished_at, amount)


# --- failure --------------------------------------------------------------------------------------


def test_failure_leaves_no_partial_result_and_no_details(
    db: Session,
    owner: User,
    snapshot: DatasetSnapshot,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The log shows source lines of the traceback, so the value must not be written in the raise itself.
    value = "geheimer Wert"
    # The last step inside the transaction that stores issues and candidates.
    original = assessments.audit.record

    def record(session: Session, actor: Any, action: str, *args: Any, **kwargs: Any) -> None:
        if action == "assessment.completed":
            raise RuntimeError(value)
        original(session, actor, action, *args, **kwargs)

    monkeypatch.setattr(assessments.audit, "record", record)
    run = request_assessment(db, owner, payload(db, snapshot))
    assert run.status is RunStatus.FAILED
    assert run.error_message is not None
    assert run.error_message.startswith("Die Prüfung wurde wegen eines internen Fehlers abgebrochen")
    assert (run.metrics, run.readiness, run.score) == (None, None, None)
    assert issue_count(db, run) == 0
    assert db.scalar(select(func.count()).select_from(DuplicateCandidate)) == 0
    assert actions(db, run) == ["assessment.requested", "assessment.failed"]
    assert "RuntimeError" in caplog.text
    assert value not in caplog.text
    assert value not in run.error_message


def test_invalid_rule_configuration_is_explained(db: Session, owner: User, snapshot: DatasetSnapshot) -> None:
    rule_id = select(QualityRule.id).where(QualityRule.rule_code == "DQ-002").scalar_subquery()
    db.execute(
        update(RuleVersion).where(RuleVersion.rule_id == rule_id).values(configuration={"min_score": 500})
    )
    db.commit()
    run = request_assessment(db, owner, payload(db, snapshot))
    assert run.status is RunStatus.FAILED
    assert run.error_message is not None
    assert "DQ-002" in run.error_message


def test_a_failed_run_does_not_hide_the_last_good_one(
    db: Session, owner: User, snapshot: DatasetSnapshot
) -> None:
    good = assess(db, owner, snapshot)
    db.execute(update(QualityRule).values(enabled=False))
    db.commit()
    failed = request_assessment(db, owner, payload(db, snapshot))
    assert failed.error_message == "Es ist keine Qualitätsregel aktiv."
    latest = assessments.latest_completed_run(db, snapshot.dataset_id)
    assert latest is not None
    assert latest.id == good.id


# --- queue and recovery ---------------------------------------------------------------------------


def test_run_stays_queued_when_redis_is_down(
    db: Session, owner: User, snapshot: DatasetSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "job_mode", "queue")
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    run = request_assessment(db, owner, payload(db, snapshot))
    assert run.status is RunStatus.QUEUED
    assert recover_runs() == [run.id]
    execute_run(run.id)
    db.refresh(run)
    assert run.status is RunStatus.COMPLETED


def test_request_is_committed_before_it_is_enqueued(
    db: Session, owner: User, snapshot: DatasetSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[RunStatus] = []

    def worker_is_faster(run_id: uuid.UUID) -> bool:
        execute_run(run_id)  # own transactions, only sees committed data
        seen.append(RunStatus.COMPLETED)
        return True

    monkeypatch.setattr(get_settings(), "job_mode", "queue")
    monkeypatch.setattr(queue, "enqueue_assessment", worker_is_faster)
    assert request_assessment(db, owner, payload(db, snapshot)).status is RunStatus.COMPLETED
    assert seen


def test_only_one_worker_can_claim_a_run(db: Session, owner: User, snapshot: DatasetSnapshot) -> None:
    run = queued_run(db, owner, snapshot)
    assert assessments._claim(run.id) is not None
    assert assessments._claim(run.id) is None
    execute_run(run.id)
    db.refresh(run)
    assert run.status is RunStatus.RUNNING  # the second worker did not touch it


def test_result_of_an_attempt_that_was_replaced_is_discarded(
    db: Session, owner: User, snapshot: DatasetSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = queued_run(db, owner, snapshot)
    original = assessments.run_rules

    def slow(*args: Any) -> Any:
        # Meanwhile the recovery released the run and another worker started it.
        db.execute(update(AssessmentRun).values(started_at=utcnow() + timedelta(minutes=30)))
        db.commit()
        return original(*args)

    monkeypatch.setattr(assessments, "run_rules", slow)
    execute_run(run.id)
    db.refresh(run)
    assert run.status is RunStatus.RUNNING
    assert issue_count(db, run) == 0


def test_stale_runs_are_started_again_but_not_forever(
    db: Session, owner: User, snapshot: DatasetSnapshot
) -> None:
    run = queued_run(db, owner, snapshot)

    def lose_worker(age: timedelta) -> None:
        db.execute(update(AssessmentRun).values(status=RunStatus.RUNNING, started_at=utcnow() - age))
        db.commit()

    lose_worker(timedelta(minutes=1))
    assert recover_runs() == []  # may still be working
    for _ in range(assessments.MAX_ATTEMPTS - 1):
        lose_worker(timedelta(days=1))
        assert recover_runs() == [run.id]
    lose_worker(timedelta(days=1))
    assert recover_runs() == []
    db.refresh(run)
    assert run.status is RunStatus.FAILED
    assert run.error_message is not None
    assert "unerwartet beendet" in run.error_message


# --- readiness after review -----------------------------------------------------------------------


def test_review_decisions_change_only_the_current_view(
    db: Session, owner: User, snapshot: DatasetSnapshot
) -> None:
    run = assess(db, owner, snapshot)
    stored = run.readiness
    result, progress = after_review(db, run)
    assert result.model_dump(mode="json") == stored  # nothing decided yet
    assert progress.issues_open == progress.issues_total == issue_count(db, run)
    assert (progress.duplicates_total, progress.duplicates_open) == (1, 1)

    db.execute(
        update(QualityIssue).where(QualityIssue.rule_code == "DQ-003").values(status=IssueStatus.WAIVED)
    )
    db.commit()
    waived, progress = after_review(db, run)
    assert waived.score == result.score
    assert waived.open_blocking_issues == result.open_blocking_issues - 1
    assert progress.issues_decided == 1

    db.execute(update(QualityIssue).values(status=IssueStatus.FALSE_POSITIVE))
    db.commit()
    cleared, _ = after_review(db, run)
    assert cleared.score == 100.0
    assert cleared.open_blocking_issues == 0
    # Seven of the thirteen required groups were not delivered; no review can change that.
    assert cleared.status is ReadinessStatus.REQUIRES_REMEDIATION
    db.refresh(run)
    assert run.readiness == stored


@pytest.mark.parametrize(
    ("status", "previous", "uniqueness"),
    [
        (DuplicateStatus.NEW, None, 0.0),
        (DuplicateStatus.CONFIRMED, None, 0.0),
        (DuplicateStatus.NOT_DUPLICATE, None, 100.0),
        (DuplicateStatus.RESOLVED, DuplicateStatus.CONFIRMED, 0.0),
        (DuplicateStatus.RESOLVED, DuplicateStatus.NOT_DUPLICATE, 100.0),
    ],
)
def test_duplicate_decision_counts_for_uniqueness(
    db: Session,
    owner: User,
    snapshot: DatasetSnapshot,
    status: DuplicateStatus,
    previous: DuplicateStatus | None,
    uniqueness: float,
) -> None:
    run = assess(db, owner, snapshot)
    candidate = db.scalars(select(DuplicateCandidate)).one()
    candidate.status = status
    if previous:
        db.add(
            ReviewDecision(
                subject_type="duplicate",
                subject_id=candidate.id,
                from_status=previous.value,
                to_status=status.value,
                decided_by=owner.id,
            )
        )
    db.commit()
    result, _ = after_review(db, run)
    values = {c.key: c.value for c in result.components}
    assert values["uniqueness"] == uniqueness  # both partners form the pair


# --- reference data -------------------------------------------------------------------------------


def test_reference_data_is_complete_and_never_overwritten(db: Session) -> None:
    sync_reference_data(db)
    rule = db.scalars(select(QualityRule).where(QualityRule.rule_code == "DQ-021")).one()
    rule.enabled = False
    profile = db.scalars(select(MigrationProfile).where(MigrationProfile.code == "custom_scope")).one()
    profile.name_de = "Mein Umfang"
    db.commit()

    sync_reference_data(db)
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(QualityRule)) == len(RULES)
    assert db.scalar(select(func.count()).select_from(RuleVersion)) == len(RULES)
    assert db.scalar(select(func.count()).select_from(MigrationProfile)) == 4
    assert db.scalar(select(func.count()).select_from(MappingProfile)) == 1
    assert not db.get_one(QualityRule, rule.id).enabled
    assert db.get_one(MigrationProfile, profile.id).name_de == "Mein Umfang"


# --- API ------------------------------------------------------------------------------------------


@pytest.fixture
def api(client_for: Callable[..., Any], db: Session) -> tuple[Any, dict[str, str]]:
    """Client of a consultant and the ids of a data set this user owns."""
    client = client_for(Role.SAP_CONSULTANT, "consultant")
    sync_reference_data(db)
    user = db.scalars(select(User).where(User.username == "consultant")).one()
    dataset = Dataset(name="API-Bestand", owner_id=user.id)
    db.add(dataset)
    db.flush()
    created = create_snapshot(db, dataset, kind=SnapshotKind.IMPORT, created_by=user, new_records=RECORDS)
    db.commit()
    return client, {
        "dataset_id": str(dataset.id),
        "snapshot_id": str(created.id),
        "profile_id": str(profile_id(db)),
    }


def _body(ids: dict[str, str]) -> dict[str, str]:
    return {"snapshot_id": ids["snapshot_id"], "profile_id": ids["profile_id"], "as_of_date": "2026-01-01"}


def test_api_request_read_and_list(api: tuple[Any, dict[str, str]]) -> None:
    client, ids = api
    empty = client.get("/api/v1/migration/readiness", params={"dataset_id": ids["dataset_id"]}).json()
    assert (empty["status"], empty["assessment"]) == ("not_assessed", None)

    response = client.post("/api/v1/assessments", json=_body(ids))
    assert response.status_code == 202, response.text
    created = response.json()
    assert created["dataset_name"] == "API-Bestand"
    assert created["profile_name"] == "Selektive Stammdatenübernahme"
    assert created["requested_by"]["display_name"] == "Consultant"
    assert created["issues_total"] > 0

    detail = client.get(f"/api/v1/assessments/{created['id']}").json()
    assert detail["metrics"]["issues_total"] == created["issues_total"]
    assert detail["readiness"]["formula_de"].startswith("Score = (")

    client.post("/api/v1/assessments", json=_body(ids))
    page = client.get("/api/v1/assessments", params={"dataset_id": ids["dataset_id"], "page_size": 1}).json()
    assert (page["total"], len(page["items"])) == (2, 1)
    assert page["items"][0]["id"] != created["id"]  # newest first
    assert client.get("/api/v1/assessments", params={"status": "failed"}).json()["total"] == 0

    params = {"dataset_id": ids["dataset_id"], "run_id": created["id"]}
    overview = client.get("/api/v1/migration/readiness", params=params).json()
    assert overview["assessment"]["id"] == created["id"]
    assert overview["status"] == "requires_remediation"
    assert overview["after_review"] == overview["at_assessment"]
    assert "garantiert keine erfolgreiche Migration" in overview["disclaimer_de"]


def test_api_foreign_user_sees_nothing(
    api: tuple[Any, dict[str, str]], client_for: Callable[..., Any]
) -> None:
    client, ids = api
    run_id = client.post("/api/v1/assessments", json=_body(ids)).json()["id"]
    stranger = client_for(Role.SAP_CONSULTANT, "stranger")
    assert stranger.post("/api/v1/assessments", json=_body(ids)).status_code == 404
    assert stranger.get(f"/api/v1/assessments/{run_id}").status_code == 404
    assert stranger.get("/api/v1/assessments").json()["total"] == 0
    params = {"dataset_id": ids["dataset_id"]}
    assert stranger.get("/api/v1/assessments", params=params).status_code == 404
    assert stranger.get("/api/v1/migration/readiness", params=params).status_code == 404


def test_api_run_of_another_data_set_is_not_found(api: tuple[Any, dict[str, str]], db: Session) -> None:
    client, ids = api
    run_id = client.post("/api/v1/assessments", json=_body(ids)).json()["id"]
    user = db.scalars(select(User).where(User.username == "consultant")).one()
    other = Dataset(name="Anderer Bestand", owner_id=user.id)
    db.add(other)
    db.commit()
    params = {"dataset_id": str(other.id), "run_id": run_id}
    assert client.get("/api/v1/migration/readiness", params=params).status_code == 404


@pytest.mark.parametrize("role", [Role.DATA_STEWARD, Role.REVIEWER, Role.AUDITOR])
def test_api_roles_without_permission_cannot_start_a_run(
    api: tuple[Any, dict[str, str]], client_for: Callable[..., Any], role: Role
) -> None:
    _, ids = api
    assert client_for(role).post("/api/v1/assessments", json=_body(ids)).status_code == 403


def test_api_unknown_profile_and_login(api: tuple[Any, dict[str, str]], anonymous: Any) -> None:
    client, ids = api
    body = _body(ids) | {"profile_id": str(uuid.uuid4())}
    assert client.post("/api/v1/assessments", json=body).status_code == 404
    assert anonymous.get("/api/v1/assessments").status_code == 401


def test_api_running_assessment_is_shown_as_in_progress(
    api: tuple[Any, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ids = api
    monkeypatch.setattr(get_settings(), "job_mode", "queue")
    monkeypatch.setattr(queue, "enqueue_assessment", lambda _: True)
    created = client.post("/api/v1/assessments", json=_body(ids)).json()
    assert (created["status"], created["readiness_status"]) == ("queued", "assessment_in_progress")
    params = {"dataset_id": ids["dataset_id"]}
    overview = client.get("/api/v1/migration/readiness", params=params).json()
    assert overview["status"] == "assessment_in_progress"
    assert overview["after_review"] is None
