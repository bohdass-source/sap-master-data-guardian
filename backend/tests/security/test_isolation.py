"""User B must not learn anything about objects of user A: always 404, exactly like unknown ids."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from app.core.db import session_scope
from app.domain.enums import IssueStatus, Role
from app.models import AuditEvent, Dataset, IssueComment, ReviewDecision, User
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api_factories import (
    make_dataset,
    make_duplicate,
    make_import,
    make_issue,
    make_profile,
    make_proposal,
    make_report,
    make_run,
    share,
)
from conftest import ApiClient

ClientFor = Callable[..., ApiClient]
Ids = dict[str, Any]


@pytest.fixture
def ids(db: Session, make_user: Callable[..., User]) -> Ids:
    """All kinds of objects that belong to user A."""
    owner = make_user(Role.DATA_STEWARD, "user_a")
    dataset, snapshot = make_dataset(db, owner)
    run = make_run(db, snapshot)
    issue = make_issue(db, run, status=IssueStatus.IN_REVIEW)
    return {
        "owner": owner,
        "dataset": dataset.id,
        "snapshot": snapshot.id,
        "run": run.id,
        "issue": issue.id,
        "proposal": make_proposal(db, issue, owner).id,
        "duplicate": make_duplicate(db, run).id,
        "import": make_import(db, dataset, owner).id,
        "report": make_report(db, run, owner).id,
        "profile": make_profile(db).id,
        "file": uuid.uuid4(),
    }


READ = [
    "/datasets/{dataset}",
    "/datasets/{dataset}/snapshots/{snapshot}/records?entity_type=business_partners",
    "/imports?dataset_id={dataset}",
    "/imports/{import}",
    "/imports/{import}/files/{file}/rows",
    "/imports/{import}/errors.csv",
    "/assessments?dataset_id={dataset}",
    "/assessments/{run}",
    "/quality/issues?dataset_id={dataset}",
    "/quality/issues?run_id={run}",
    "/quality/issues/{issue}",
    "/quality/proposals?dataset_id={dataset}",
    "/duplicates?dataset_id={dataset}",
    "/duplicates?run_id={run}",
    "/duplicates/{duplicate}",
    "/migration/readiness?dataset_id={dataset}",
    "/dashboard?dataset_id={dataset}",
    "/reports?dataset_id={dataset}",
    "/reports/{report}/download",
    "/ai/priorities?run_id={run}",
]
WRITE: list[tuple[Role, str, str, dict[str, Any]]] = [
    (Role.DATA_STEWARD, "PUT", "/datasets/{dataset}/access", {"user_ids": []}),
    (Role.DATA_STEWARD, "POST", "/datasets/{dataset}/corrections/apply", {"snapshot_id": "{snapshot}"}),
    (
        Role.DATA_STEWARD,
        "PUT",
        "/imports/{import}/files/{file}/mapping",
        {"entity_type": "devices", "column_mapping": {}},
    ),
    (Role.DATA_STEWARD, "POST", "/imports/{import}/commit", {}),
    (Role.DATA_STEWARD, "POST", "/imports/{import}/discard", {}),
    (
        Role.DATA_STEWARD,
        "POST",
        "/imports/from-source",
        {"source": "synthetic_clean", "dataset_id": "{dataset}"},
    ),
    (
        Role.DATA_STEWARD,
        "POST",
        "/quality/proposals",
        {
            "snapshot_id": "{snapshot}",
            "entity_type": "business_partners",
            "entity_id": "BP-1",
            "field": "city",
            "new_value": "x",
            "reason": "x",
        },
    ),
    (Role.REVIEWER, "POST", "/quality/issues/{issue}/transition", {"status": "waived", "comment": "x"}),
    (Role.REVIEWER, "PUT", "/quality/issues/{issue}/assignee", {"user_id": None}),
    (Role.REVIEWER, "POST", "/quality/issues/{issue}/comments", {"body": "x"}),
    (
        Role.DATA_STEWARD,
        "POST",
        "/quality/issues/{issue}/proposals",
        {"field": "city", "new_value": "x", "reason": "x"},
    ),
    (Role.REVIEWER, "POST", "/quality/proposals/{proposal}/decision", {"decision": "approved"}),
    (Role.REVIEWER, "POST", "/duplicates/{duplicate}/review", {"status": "in_review"}),
    (
        Role.REVIEWER,
        "POST",
        "/reports/generate",
        {"report_type": "issues_report", "report_format": "csv", "run_id": "{run}"},
    ),
    (
        Role.REVIEWER,
        "POST",
        "/reports/generate",
        {"report_type": "data_export", "report_format": "csv", "snapshot_id": "{snapshot}"},
    ),
    (Role.REVIEWER, "DELETE", "/reports/{report}", {}),
    (Role.REVIEWER, "POST", "/ai/explain-issue", {"issue_id": "{issue}"}),
    (Role.REVIEWER, "POST", "/ai/ticket-draft", {"issue_id": "{issue}"}),
    (Role.REVIEWER, "POST", "/ai/summarize", {"run_id": "{run}"}),
]


def _fill(value: Any, ids: Ids) -> Any:
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    return value.format(**ids) if isinstance(value, str) else value


def _call(client: ApiClient, method: str, path: str, body: dict[str, Any] | None, ids: Ids) -> Any:
    return client.request(method, "/api/v1" + _fill(path, ids), json=_fill(body, ids))


def _error(response: Any) -> tuple[int, str, str]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["message"]


@pytest.mark.parametrize("path", READ)
def test_foreign_objects_cannot_be_read(client_for: ClientFor, ids: Ids, path: str) -> None:
    client = client_for(Role.REVIEWER)
    foreign = _error(_call(client, "GET", path, None, ids))
    unknown = _error(_call(client, "GET", path, None, {k: uuid.uuid4() for k in ids}))
    assert foreign[:2] == (404, "not_found")
    assert foreign == unknown, "the answer must not reveal that the object exists"


@pytest.mark.parametrize(("role", "method", "path", "body"), WRITE)
def test_foreign_objects_cannot_be_changed(
    client_for: ClientFor, db: Session, ids: Ids, role: Role, method: str, path: str, body: dict[str, Any]
) -> None:
    client = client_for(role)
    foreign = _error(_call(client, method, path, body, ids))
    unknown_ids = {k: uuid.uuid4() for k in ids} | {"profile": ids["profile"]}
    assert foreign[:2] == (404, "not_found")
    assert foreign == _error(_call(client, method, path, body, unknown_ids))
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(ReviewDecision)) == 0
        assert session.scalar(select(func.count()).select_from(IssueComment)) == 0
        assert set(session.scalars(select(AuditEvent.action))) == {"auth.login"}


def test_foreign_upload_target(client_for: ClientFor, ids: Ids) -> None:
    response = client_for(Role.DATA_STEWARD).post(
        "/api/v1/imports",
        files={"files": ("geraete.csv", b"device_number\nGE-1\n", "text/csv")},
        data={"dataset_id": str(ids["dataset"])},
    )
    assert _error(response)[:2] == (404, "not_found")


@pytest.mark.parametrize(
    "path", ["/datasets", "/quality/issues", "/duplicates", "/assessments", "/reports", "/imports"]
)
def test_lists_do_not_contain_foreign_objects(client_for: ClientFor, ids: Ids, path: str) -> None:
    body = client_for(Role.DATA_STEWARD, "user_b").get(f"/api/v1{path}").json()
    assert (body["items"], body["total"]) == ([], 0)


def test_filtering_by_a_foreign_snapshot_finds_nothing(client_for: ClientFor, ids: Ids) -> None:
    client = client_for(Role.REVIEWER)
    body = _call(client, "GET", "/assessments?snapshot_id={snapshot}", None, ids).json()
    assert (body["items"], body["total"]) == ([], 0)


def test_shared_access_opens_the_objects_and_revoking_closes_them(
    client_for: ClientFor, db: Session, ids: Ids
) -> None:
    client = client_for(Role.REVIEWER)
    reviewer = db.scalars(select(User).where(User.username == "reviewer")).one()
    share(db, db.get_one(Dataset, ids["dataset"]), reviewer)
    paths = ["/datasets/{dataset}", "/quality/issues/{issue}", "/duplicates/{duplicate}"]
    assert [_call(client, "GET", p, None, ids).status_code for p in paths] == [200, 200, 200]

    owner = ApiClient(client.app).login("user_a")
    owner.put(f"/api/v1/datasets/{ids['dataset']}/access", json={"user_ids": []})
    assert [_call(client, "GET", p, None, ids).status_code for p in paths] == [404, 404, 404]


@pytest.mark.parametrize("role", [Role.ADMIN, Role.AUDITOR])
def test_organisation_wide_roles_see_everything(client_for: ClientFor, ids: Ids, role: Role) -> None:
    client = client_for(role)
    for path in ("/datasets/{dataset}", "/quality/issues/{issue}", "/duplicates/{duplicate}"):
        assert _call(client, "GET", path, None, ids).status_code == 200


def test_deleted_datasets_are_gone_for_everyone(client_for: ClientFor, db: Session, ids: Ids) -> None:
    admin = client_for(Role.ADMIN)
    assert admin.delete(f"/api/v1/datasets/{ids['dataset']}").status_code == 204
    for path in READ:
        if path.startswith("/imports/{import}/files"):
            continue
        assert _call(admin, "GET", path, None, ids).status_code == 404, path
