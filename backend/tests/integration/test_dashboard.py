from collections.abc import Callable

from app.domain.enums import IssueStatus, Role, RunStatus, Severity
from app.models import User
from sqlalchemy import select
from sqlalchemy.orm import Session

from api_factories import make_dataset, make_issue, make_run
from conftest import ApiClient

DASHBOARD = "/api/v1/dashboard"
EMPTY = {
    "assessment": None,
    "metrics": None,
    "readiness": None,
    "review": None,
    "critical_issues": None,
    "trend": [],
}


def test_without_any_data(client_for: Callable[..., ApiClient]) -> None:
    assert client_for(Role.REVIEWER).get(DASHBOARD).json() == {"dataset_id": None} | EMPTY


def test_dataset_without_assessment_shows_no_numbers(
    client_for: Callable[..., ApiClient], db: Session
) -> None:
    client = client_for(Role.DATA_STEWARD)
    dataset, snapshot = make_dataset(db, db.scalars(select(User)).one())
    make_run(db, snapshot, status=RunStatus.RUNNING)
    body = client.get(DASHBOARD, params={"dataset_id": str(dataset.id)}).json()
    assert body == {"dataset_id": str(dataset.id)} | EMPTY


def test_figures_of_the_latest_run(client_for: Callable[..., ApiClient], db: Session) -> None:
    client = client_for(Role.DATA_STEWARD)
    owner = db.scalars(select(User)).one()
    dataset, snapshot = make_dataset(db, owner)
    runs = [make_run(db, snapshot, score=50 + i, issues_total=i) for i in range(22)]
    latest = runs[-1]
    for number, status in enumerate(
        (IssueStatus.OPEN, IssueStatus.IN_REVIEW, IssueStatus.APPROVED, IssueStatus.FALSE_POSITIVE)
    ):
        make_issue(
            db, latest, severity=Severity.CRITICAL, rule_code="DQ-003", entity_id=f"K{number}", status=status
        )
    make_issue(db, latest)
    make_issue(db, runs[0], severity=Severity.CRITICAL, rule_code="DQ-003")
    older, _ = make_dataset(db, owner, "Nie geprüft")

    body = client.get(DASHBOARD).json()
    assert body["dataset_id"] == str(dataset.id) != str(older.id)
    assert body["assessment"]["id"] == str(latest.id)
    assert body["metrics"]["issues_total"] == 21
    assert body["critical_issues"] == 2
    assert body["readiness"]["status"] == "requires_remediation"
    assert body["review"] is not None
    assert [p["run_id"] for p in body["trend"]] == [str(r.id) for r in runs[2:]], "latest 20, oldest first"
    assert (body["trend"][-1]["score"], body["trend"][-1]["issues_total"]) == (71, 21)


def test_only_visible_datasets_count(client_for: Callable[..., ApiClient], db: Session) -> None:
    client_for(Role.DATA_STEWARD)
    owner = db.scalars(select(User)).one()
    dataset, snapshot = make_dataset(db, owner)
    make_run(db, snapshot)
    reviewer = client_for(Role.REVIEWER)
    assert reviewer.get(DASHBOARD).json()["dataset_id"] is None
    assert reviewer.get(DASHBOARD, params={"dataset_id": str(dataset.id)}).status_code == 404
    assert client_for(Role.AUDITOR).get(DASHBOARD).json()["dataset_id"] == str(dataset.id)
