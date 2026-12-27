"""Every state-changing route and every sensitive GET route against every role.

The expected roles are written out by hand on purpose: a change of ROLE_PERMISSIONS or of a
router must show up here as a failing test.
"""

import re
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from app.domain.enums import IssueStatus, ProposalStatus, Role
from app.main import create_app
from app.models import User
from sqlalchemy import select
from sqlalchemy.orm import Session

from api_factories import make_dataset, make_issue, make_proposal, make_run
from conftest import PASSWORD, ApiClient

ADMIN, CONSULTANT, STEWARD, REVIEWER, AUDITOR, EMPLOYEE = (
    Role.ADMIN,
    Role.SAP_CONSULTANT,
    Role.DATA_STEWARD,
    Role.REVIEWER,
    Role.AUDITOR,
    Role.EMPLOYEE,
)
EVERYONE = {ADMIN, CONSULTANT, STEWARD, REVIEWER, AUDITOR, EMPLOYEE}
WORKERS = EVERYONE - {AUDITOR, EMPLOYEE}
IMPORTERS = {ADMIN, CONSULTANT, STEWARD}
LEADS = {ADMIN, CONSULTANT}
ID = str(uuid.UUID(int=7))  # exists nowhere, so allowed calls change nothing
USER = {"username": "neu", "display_name": "Neu", "role": "auditor", "password": PASSWORD}
PROFILE = {"code": "neu", "name_de": "Neu", "configuration": {}}
CHANGE = {
    "snapshot_id": ID,
    "entity_type": "business_partners",
    "entity_id": "BP-1",
    "field": "city",
    "new_value": "x",
    "reason": "x",
}

Case = tuple[str, str, set[Role], dict[str, Any]]
MATRIX: list[Case] = [
    ("GET", "/users", LEADS, {}),
    ("POST", "/users", LEADS, {"json": USER}),
    ("PATCH", "/users/{id}", LEADS, {"json": {}}),
    ("DELETE", "/datasets/{id}", LEADS, {}),
    ("PUT", "/datasets/{id}/access", EVERYONE, {"json": {"user_ids": []}}),  # then: owner or admin only
    ("POST", "/datasets/{id}/corrections/apply", {ADMIN, CONSULTANT, STEWARD}, {"json": {"snapshot_id": ID}}),
    (
        "POST",
        "/imports",
        IMPORTERS,
        {"files": {"files": ("a.csv", b"a;b\n1;2\n")}, "data": {"dataset_id": ID}},
    ),
    ("POST", "/imports/from-source", IMPORTERS, {"json": {"source": "synthetic_clean", "dataset_id": ID}}),
    (
        "PUT",
        "/imports/{id}/files/{id}/mapping",
        IMPORTERS,
        {"json": {"entity_type": "devices", "column_mapping": {}}},
    ),
    ("POST", "/imports/{id}/commit", IMPORTERS, {"json": {}}),
    ("POST", "/imports/{id}/discard", IMPORTERS, {}),
    ("PATCH", "/rules/{id}", LEADS, {"json": {}}),
    ("POST", "/profiles", LEADS, {"json": PROFILE}),
    ("PATCH", "/profiles/{id}", LEADS, {"json": {}}),
    ("POST", "/assessments", LEADS, {"json": {"snapshot_id": ID, "profile_id": ID}}),
    ("POST", "/quality/issues/{id}/transition", WORKERS, {"json": {"status": "in_review"}}),
    ("PUT", "/quality/issues/{id}/assignee", WORKERS, {"json": {"user_id": None}}),
    ("POST", "/quality/issues/{id}/comments", WORKERS, {"json": {"body": "x"}}),
    (
        "POST",
        "/quality/issues/{id}/proposals",
        {ADMIN, CONSULTANT, STEWARD},
        {"json": {"field": "city", "new_value": "x", "reason": "x"}},
    ),
    ("GET", f"/quality/proposals?dataset_id={ID}", EVERYONE, {}),
    ("POST", "/quality/proposals", {ADMIN, CONSULTANT, STEWARD}, {"json": CHANGE}),
    (
        "POST",
        "/quality/proposals/{id}/decision",
        {ADMIN, CONSULTANT, REVIEWER},
        {"json": {"decision": "approved"}},
    ),
    ("POST", "/duplicates/{id}/review", WORKERS, {"json": {"status": "in_review"}}),
    ("PATCH", "/migration/mappings/{id}", LEADS, {"json": {}}),
    (
        "POST",
        "/reports/generate",
        WORKERS,
        {"json": {"report_type": "issues_report", "report_format": "csv", "run_id": ID}},
    ),
    ("DELETE", "/reports/{id}", WORKERS, {}),
    ("GET", "/reports/{id}/download", EVERYONE, {}),
    ("GET", "/ai/status", WORKERS, {}),
    ("GET", f"/ai/priorities?run_id={ID}", WORKERS, {}),
    ("POST", "/ai/explain-issue", WORKERS, {"json": {"issue_id": ID}}),
    ("POST", "/ai/summarize", WORKERS, {"json": {"run_id": ID}}),
    ("POST", "/ai/ticket-draft", WORKERS, {"json": {"issue_id": ID}}),
    ("GET", "/audit", {ADMIN, CONSULTANT, AUDITOR}, {}),
    # Readable for every role; what is visible is decided per data set (test_isolation.py).
    ("GET", "/users/directory", EVERYONE, {}),
    ("GET", "/catalog", EVERYONE, {}),
    ("GET", "/datasets", EVERYONE, {}),
    ("GET", "/datasets/{id}", EVERYONE, {}),
    ("GET", "/rules", EVERYONE, {}),
    ("GET", "/profiles", EVERYONE, {}),
    ("GET", "/assessments", EVERYONE, {}),
    ("GET", "/quality/issues", EVERYONE, {}),
    ("GET", "/duplicates", EVERYONE, {}),
    ("GET", "/dashboard", EVERYONE, {}),
    ("GET", "/reports", EVERYONE, {}),
]
SESSION_ROUTES = {("POST", "/auth/login"), ("POST", "/auth/logout")}


def _route(method: str, path: str) -> tuple[str, str]:
    return method, re.sub(r"\{[^}]+\}", "{id}", path.split("?")[0]).removeprefix("/api/v1")


def test_matrix_covers_every_state_changing_route() -> None:
    routes = {
        _route(method.upper(), path)
        for path, operations in create_app().openapi()["paths"].items()
        for method in operations
        if method != "get"
    }
    covered = {_route(method, path) for method, path, _, _ in MATRIX if method != "GET"}
    assert routes - SESSION_ROUTES == covered


@pytest.mark.parametrize("role", list(Role))
def test_role_matrix(client_for: Callable[..., ApiClient], role: Role) -> None:
    client = client_for(role)
    wrong = []
    for method, path, allowed, arguments in MATRIX:
        url = "/api/v1" + path.replace("{id}", ID)
        response = client.request(method, url, **arguments)
        code = response.json()["error"]["code"] if response.status_code >= 400 else ""
        if role in allowed:
            # Allowed calls reach the service: the object is unknown (404) or the call succeeds.
            ok = response.status_code in (200, 201, 404) and not code.startswith("http_")
        else:
            ok = (response.status_code, code) == (403, "forbidden")
        if not ok:
            wrong.append((method, path, response.status_code, code))
    assert wrong == []


def test_nothing_works_without_a_session(anonymous: ApiClient) -> None:
    wrong = []
    for method, path, _, arguments in MATRIX:
        response = anonymous.request(method, "/api/v1" + path.replace("{id}", ID), **arguments)
        if response.status_code != 401:
            wrong.append((method, path, response.status_code))
    assert wrong == []


def test_unmasking_personal_data(client_for: Callable[..., ApiClient], db: Session) -> None:
    """Checked on a data set that every role can see."""
    clients = {role: client_for(role) for role in Role}
    dataset, snapshot = make_dataset(db, db.scalars(select(User).where(User.role == ADMIN)).one())
    everyone = [str(i) for i in db.scalars(select(User.id))]
    shared = clients[ADMIN].put(f"/api/v1/datasets/{dataset.id}/access", json={"user_ids": everyone})
    assert shared.status_code == 200
    url = f"/api/v1/datasets/{dataset.id}/snapshots/{snapshot.id}/records?entity_type=business_partners"
    assert {r for r, c in clients.items() if c.get(url).status_code == 200} == EVERYONE
    assert {r for r, c in clients.items() if c.get(f"{url}&unmask=true").status_code == 200} == {
        ADMIN,
        CONSULTANT,
        STEWARD,
        REVIEWER,
    }


@pytest.mark.parametrize(
    ("current", "target", "allowed"),
    [
        (IssueStatus.OPEN, "in_review", WORKERS),
        (IssueStatus.IN_REVIEW, "approved", {ADMIN, CONSULTANT, REVIEWER}),
        (IssueStatus.IN_REVIEW, "rejected", {ADMIN, CONSULTANT, REVIEWER}),
        (IssueStatus.IN_REVIEW, "false_positive", {ADMIN, CONSULTANT, REVIEWER}),
        (IssueStatus.IN_REVIEW, "waived", {ADMIN, CONSULTANT, REVIEWER}),
        (IssueStatus.APPROVED, "resolved", {ADMIN, CONSULTANT, STEWARD}),
        (IssueStatus.APPROVED, "in_review", {ADMIN, CONSULTANT, REVIEWER}),
        (IssueStatus.REJECTED, "in_review", WORKERS),
        (IssueStatus.FALSE_POSITIVE, "in_review", {ADMIN, CONSULTANT, REVIEWER}),
        (IssueStatus.WAIVED, "in_review", {ADMIN, CONSULTANT, REVIEWER}),
    ],
)
def test_who_may_change_an_issue(
    client_for: Callable[..., ApiClient],
    db: Session,
    current: IssueStatus,
    target: str,
    allowed: set[Role],
) -> None:
    clients = {role: client_for(role) for role in Role}
    dataset, snapshot = make_dataset(db, db.scalars(select(User).where(User.role == ADMIN)).one())
    everyone = [str(i) for i in db.scalars(select(User.id))]
    clients[ADMIN].put(f"/api/v1/datasets/{dataset.id}/access", json={"user_ids": everyone})
    run = make_run(db, snapshot)
    result, offered = {}, {}
    for number, (role, client) in enumerate(clients.items()):
        issue = make_issue(db, run, entity_id=f"K{number}", status=current)
        url = f"/api/v1/quality/issues/{issue.id}"
        offered[role] = target in client.get(url).json()["allowed_transitions"]
        body = {"status": target, "comment": "Grund"}
        result[role] = client.post(f"{url}/transition", json=body).status_code
    assert result == {role: 200 if role in allowed else 403 for role in Role}
    assert {role for role, yes in offered.items() if yes} == allowed


def test_dataset_owner_role_does_not_extend_permissions(
    client_for: Callable[..., ApiClient], db: Session
) -> None:
    """Owning a data set makes it visible, but does not add rights a role does not have."""
    client = client_for(EMPLOYEE)
    owner = db.scalars(select(User)).one()
    dataset, snapshot = make_dataset(db, owner)
    issue = make_issue(db, make_run(db, snapshot), status=IssueStatus.IN_REVIEW)
    proposal = make_proposal(db, issue, owner, status=ProposalStatus.PROPOSED)
    assert client.get(f"/api/v1/datasets/{dataset.id}").status_code == 200
    assert client.delete(f"/api/v1/datasets/{dataset.id}").status_code == 403
    url = f"/api/v1/quality/proposals/{proposal.id}/decision"
    assert client.post(url, json={"decision": "approved"}).status_code == 403
