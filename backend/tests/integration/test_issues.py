import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from app.core.db import session_scope
from app.core.errors import ConflictError
from app.domain.enums import (
    EntityType,
    IssueStatus,
    ProposalStatus,
    Role,
    RuleCategory,
    RunStatus,
    Severity,
)
from app.models import AuditEvent, CorrectionProposal, Dataset, QualityIssue, ReviewDecision, User
from app.schemas.issues import IssueTransition
from app.services import issues
from sqlalchemy import select
from sqlalchemy.orm import Session

from api_factories import add_snapshot, make_dataset, make_issue, make_proposal, make_run, seed_rule, share
from conftest import ApiClient

ISSUES = "/api/v1/quality/issues"
ClientFor = Callable[..., ApiClient]


class World:
    """One data set shared with a client per role."""

    def __init__(self, db: Session, client_for: ClientFor) -> None:
        self.db = db
        self.clients = {role: client_for(role) for role in Role}
        self.users = {u.role: u for u in db.scalars(select(User))}
        self.dataset, self.snapshot = make_dataset(db, self.users[Role.DATA_STEWARD])
        share(db, self.dataset, self.users[Role.SAP_CONSULTANT], self.users[Role.REVIEWER])
        self.run = make_run(db, self.snapshot)

    def move(
        self, role: Role, issue: QualityIssue, status: str, comment: str = ""
    ) -> tuple[int, dict[str, Any]]:
        response = self.clients[role].post(
            f"{ISSUES}/{issue.id}/transition", json={"status": status, "comment": comment}
        )
        return response.status_code, response.json()


@pytest.fixture
def world(db: Session, client_for: ClientFor) -> World:
    return World(db, client_for)


def _keys(client: ApiClient, **params: object) -> list[str]:
    response = client.get(ISSUES, params=params)
    assert response.status_code == 200, response.text
    assert response.json()["total"] == len(response.json()["items"])
    return [i["entity_id"] for i in response.json()["items"]]


class TestList:
    @pytest.fixture
    def client(self, world: World) -> ApiClient:
        db, run = world.db, world.run
        reviewer = world.users[Role.REVIEWER]
        make_issue(db, run, entity_id="A", severity=Severity.MEDIUM, status=IssueStatus.IN_REVIEW)
        make_issue(db, run, entity_id="B", rule_code="DQ-003", severity=Severity.CRITICAL)
        make_issue(
            db,
            run,
            entity_id="C",
            rule_code="DQ-021",
            severity=Severity.LOW,
            category=RuleCategory.TIMELINESS,
            assigned_to=reviewer.id,
        )
        make_issue(
            db,
            run,
            entity_id="D_1",
            rule_code="DQ-004",
            severity=Severity.HIGH,
            entity_type=EntityType.CONTRACT,
            description="Zu 100% unvollständig",
        )
        return world.clients[Role.REVIEWER]

    def test_severity_is_sorted_by_rank(self, client: ApiClient) -> None:
        assert _keys(client) == ["B", "D_1", "A", "C"], "default: critical first"
        assert _keys(client, sort="severity", order="desc") == ["B", "D_1", "A", "C"]
        assert _keys(client, sort="severity", order="asc") == ["C", "A", "D_1", "B"]

    def test_other_sort_columns(self, client: ApiClient) -> None:
        assert _keys(client, sort="entity_id", order="asc") == ["A", "B", "C", "D_1"]
        assert _keys(client, sort="rule_code", order="asc") == ["B", "D_1", "A", "C"]
        assert _keys(client, sort="status", order="desc")[0] == "A"
        assert _keys(client, sort="created_at", order="desc") == ["D_1", "C", "B", "A"]
        assert client.get(ISSUES, params={"sort": "password_hash"}).status_code == 422

    @pytest.mark.parametrize(
        ("params", "expected"),
        [
            ({"severity": ["critical", "low"]}, ["B", "C"]),
            ({"status": ["in_review"]}, ["A"]),
            ({"rule_code": ["DQ-003", "DQ-004"]}, ["B", "D_1"]),
            ({"entity_type": ["contracts"]}, ["D_1"]),
            ({"category": "timeliness"}, ["C"]),
            ({"blocking": True}, ["B"]),
            ({"blocking": False}, ["D_1", "A", "C"]),
            ({"assigned_to": "me"}, ["C"]),
            ({"assigned_to": str(uuid.UUID(int=1))}, []),
            ({"search": "dq-003"}, ["B"]),
            ({"search": "100%"}, ["D_1"]),
            ({"search": "_"}, ["D_1"]),
            ({"search": "Postleitzahl", "severity": ["low"]}, ["C"]),
        ],
    )
    def test_filters(self, client: ApiClient, params: dict[str, object], expected: list[str]) -> None:
        assert _keys(client, **params) == expected

    def test_invalid_assignee_filter(self, client: ApiClient) -> None:
        assert client.get(ISSUES, params={"assigned_to": "you"}).status_code == 422

    def test_paging(self, client: ApiClient) -> None:
        page = client.get(ISSUES, params={"page": 2, "page_size": 3}).json()
        assert (page["total"], [i["entity_id"] for i in page["items"]]) == (4, ["C"])
        assert page["items"][0]["assigned_to"]["display_name"] == "Reviewer"
        assert page["items"][0]["rule_name"] == "Regel DQ-021"
        assert page["items"][0]["snapshot_version"] == 1

    def test_dataset_filter_uses_the_latest_completed_run(self, client: ApiClient, world: World) -> None:
        db = world.db
        newer = make_run(db, world.snapshot)
        make_issue(db, newer, entity_id="NEU")
        make_run(db, world.snapshot, status=RunStatus.FAILED)
        other_dataset, other_snapshot = make_dataset(db, world.users[Role.REVIEWER], "Andere")
        make_issue(db, make_run(db, other_snapshot), entity_id="ANDERE")

        assert _keys(client, dataset_id=world.dataset.id) == ["NEU"]
        assert len(_keys(client, dataset_id=world.dataset.id, run_id=world.run.id)) == 4
        assert _keys(client, run_id=newer.id) == ["NEU"]
        assert _keys(client, dataset_id=other_dataset.id, run_id=newer.id) == []
        assert sorted(_keys(client)) == ["ANDERE", "NEU"], "latest run of each visible data set"


def test_detail(world: World) -> None:
    db = world.db
    issue = make_issue(db, world.run)
    client = world.clients[Role.REVIEWER]
    client.post(f"{ISSUES}/{issue.id}/comments", json={"body": "Bitte prüfen"})
    detail = client.get(f"{ISSUES}/{issue.id}").json()
    assert detail["record"]["partner_number"] == "BP-1"
    assert detail["record"]["last_name"] == "M•••", "masked even for roles with access to personal data"
    assert detail["record"]["postal_code"] == "2045"
    assert (detail["rule_version"], detail["rule_configuration"]) == (1, {})
    assert detail["remediation_guidance"] == "Wert im Quellsystem prüfen."
    assert detail["evidence"] == {"reason": "format"}
    assert [(c["author"]["display_name"], c["body"]) for c in detail["comments"]] == [
        ("Reviewer", "Bitte prüfen")
    ]
    assert [(e["action"], e["action_label"]) for e in detail["timeline"]] == [
        ("issue.commented", "Kommentar hinzugefügt")
    ]
    assert "Bitte prüfen" not in str(detail["timeline"])
    assert detail["allowed_transitions"] == ["in_review"]
    assert world.clients[Role.AUDITOR].get(f"{ISSUES}/{issue.id}").json()["allowed_transitions"] == []


def test_finding_without_a_record(world: World) -> None:
    issue = make_issue(world.db, world.run, entity_id="FEHLT")
    assert world.clients[Role.REVIEWER].get(f"{ISSUES}/{issue.id}").json()["record"] is None


def test_previous_decision_comes_from_the_latest_earlier_run(world: World) -> None:
    db = world.db
    make_issue(db, world.run, status=IssueStatus.WAIVED)
    second = make_issue(db, make_run(db, world.snapshot), status=IssueStatus.FALSE_POSITIVE)
    make_issue(db, make_run(db, world.snapshot))  # still open: no decision
    current_run = make_run(db, world.snapshot)
    current = make_issue(db, current_run)
    make_issue(db, make_run(db, world.snapshot), status=IssueStatus.REJECTED)  # a later run
    unrelated = make_issue(db, current_run, entity_id="BP-2")

    client = world.clients[Role.REVIEWER]
    previous = client.get(f"{ISSUES}/{current.id}").json()["previous_decision"]
    assert (previous["issue_id"], previous["status"]) == (str(second.id), "false_positive")
    assert client.get(f"{ISSUES}/{current.id}").json()["status"] == "open", "never applied automatically"
    assert client.get(f"{ISSUES}/{unrelated.id}").json()["previous_decision"] is None


class TestTransitions:
    def test_review_and_reopen(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        status, body = world.move(Role.SAP_CONSULTANT, issue, "in_review")
        assert (status, body["status"], body["reviewed_at"]) == (200, "in_review", None)

        status, body = world.move(Role.REVIEWER, issue, "waived", "Für diesen Umfang akzeptiert")
        assert (status, body["status"]) == (200, "waived")
        assert body["reviewed_at"] is not None
        assert [(d["from_status"], d["to_status"], d["comment"]) for d in body["decisions"]] == [
            ("open", "in_review", ""),
            ("in_review", "waived", "Für diesen Umfang akzeptiert"),
        ]
        assert [e["details"] for e in body["timeline"]] == [
            {"from_status": "open", "to_status": "in_review"},
            {"from_status": "in_review", "to_status": "waived"},
        ]
        status, body = world.move(Role.REVIEWER, issue, "in_review")
        assert (status, body["reviewed_at"], body["resolved_at"]) == (200, None, None)

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            (IssueStatus.OPEN, "approved"),
            (IssueStatus.OPEN, "resolved"),
            (IssueStatus.OPEN, "open"),
            (IssueStatus.IN_REVIEW, "open"),
            (IssueStatus.IN_REVIEW, "resolved"),
            (IssueStatus.RESOLVED, "in_review"),
            (IssueStatus.WAIVED, "approved"),
        ],
    )
    def test_illegal_transitions(self, world: World, current: IssueStatus, target: str) -> None:
        issue = make_issue(world.db, world.run, status=current)
        status, body = world.move(Role.ADMIN, issue, target, "Grund")
        assert (status, body["error"]["code"]) == (409, "invalid_transition")
        assert world.db.scalars(select(ReviewDecision)).all() == []

    @pytest.mark.parametrize("target", ["rejected", "false_positive", "waived", "approved"])
    def test_decisions_need_a_justification(self, world: World, target: str) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.IN_REVIEW)
        for comment in ("", "   "):
            status, body = world.move(Role.REVIEWER, issue, target, comment)
            assert (status, body["error"]["code"]) == (422, "comment_required")
        assert world.move(Role.REVIEWER, issue, target, "Grund")[0] == 200

    def test_only_reviewers_decide(self, world: World) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.IN_REVIEW)
        for role in (Role.DATA_STEWARD, Role.AUDITOR):
            assert world.move(role, issue, "approved", "Grund")[0] == 403
        assert world.move(Role.REVIEWER, issue, "approved", "Grund")[0] == 200
        assert world.move(Role.REVIEWER, issue, "resolved")[0] == 403, "applying is the steward's task"
        status, body = world.move(Role.DATA_STEWARD, issue, "resolved")
        assert status == 200
        assert body["reviewed_at"] is not None
        assert body["resolved_at"] is not None

    def test_approval_with_an_approved_proposal_needs_no_comment(self, world: World) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.IN_REVIEW)
        steward = world.users[Role.DATA_STEWARD]
        make_proposal(world.db, issue, steward, status=ProposalStatus.APPROVED)
        assert world.move(Role.REVIEWER, issue, "approved")[0] == 200

    def test_issue_with_an_approved_correction_is_not_resolved_by_hand(self, world: World) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.APPROVED)
        steward = world.users[Role.DATA_STEWARD]
        make_proposal(world.db, issue, steward, status=ProposalStatus.APPROVED)
        client = world.clients[Role.DATA_STEWARD]
        assert client.get(f"{ISSUES}/{issue.id}").json()["allowed_transitions"] == []
        status, body = world.move(Role.DATA_STEWARD, issue, "resolved")
        assert (status, body["error"]["code"]) == (409, "correction_pending")

    def test_reopening_withdraws_the_approval_of_the_correction(self, world: World) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.APPROVED)
        steward = world.users[Role.DATA_STEWARD]
        proposal = make_proposal(world.db, issue, steward, status=ProposalStatus.APPROVED)
        status, body = world.move(Role.REVIEWER, issue, "in_review", "Neue Erkenntnis")
        assert status == 200
        assert (body["proposals"][0]["status"], body["proposals"][0]["can_decide"]) == ("proposed", True)
        assert body["timeline"][-1]["details"]["withdrawn_approvals"] == 1
        decision = world.db.scalars(
            select(ReviewDecision).where(ReviewDecision.subject_id == proposal.id)
        ).one()
        assert (decision.from_status, decision.to_status) == ("approved", "proposed")

    def test_parallel_decisions_are_serialised(self, world: World) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.IN_REVIEW)
        reviewer_id = world.users[Role.REVIEWER].id

        def decide(target: IssueStatus) -> bool:
            with session_scope() as session:
                user = session.get_one(User, reviewer_id)
                try:
                    payload = IssueTransition(status=target, comment="Grund")
                    issues.transition_issue(session, user, issue.id, payload)
                except ConflictError:
                    return False
                return True

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(decide, [IssueStatus.WAIVED, IssueStatus.REJECTED]))
        assert sorted(results) == [False, True]
        assert len(world.db.scalars(select(ReviewDecision)).all()) == 1

    @pytest.mark.parametrize("target", ["approved", "rejected", "false_positive", "waived"])
    def test_a_pending_proposal_is_decided_first(self, world: World, target: str) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.IN_REVIEW)
        make_proposal(world.db, issue, world.users[Role.DATA_STEWARD])
        client = world.clients[Role.REVIEWER]
        assert client.get(f"{ISSUES}/{issue.id}").json()["allowed_transitions"] == []
        status, body = world.move(Role.REVIEWER, issue, target, "Grund")
        assert (status, body["error"]["code"]) == (409, "proposal_pending")


def test_detail_tells_when_the_version_is_outdated(world: World) -> None:
    issue = make_issue(world.db, world.run, status=IssueStatus.IN_REVIEW)
    make_proposal(world.db, issue, world.users[Role.DATA_STEWARD])

    def shown() -> tuple[int, bool, bool]:
        body = world.clients[Role.REVIEWER].get(f"{ISSUES}/{issue.id}").json()
        proposal = body["proposals"][0]
        return body["latest_snapshot_version"], proposal["can_decide"], proposal["can_approve"]

    assert shown() == (1, True, True)
    add_snapshot(world.db, world.dataset, world.users[Role.DATA_STEWARD], world.snapshot)
    assert shown() == (2, True, False), "rejecting is still possible"


class TestAssignment:
    def test_assign_and_unassign(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        url = f"{ISSUES}/{issue.id}/assignee"
        client = world.clients[Role.SAP_CONSULTANT]
        reviewer = world.users[Role.REVIEWER]
        body = client.put(url, json={"user_id": str(reviewer.id)}).json()
        assert body["assigned_to"]["display_name"] == "Reviewer"
        client.put(url, json={"user_id": str(reviewer.id)})
        assert client.put(url, json={"user_id": None}).json()["assigned_to"] is None
        events = world.db.scalars(select(AuditEvent).where(AuditEvent.action == "issue.assigned")).all()
        assert [e.details["assigned_to"] for e in events] == [str(reviewer.id), None]

    def test_assignee_must_be_able_to_work_on_it(self, world: World, make_user: Callable[..., User]) -> None:
        issue = make_issue(world.db, world.run)
        inactive = make_user(Role.ADMIN, "inaktiv")
        inactive.is_active = False
        world.db.commit()
        without_access = make_user(Role.REVIEWER, "fremd")
        auditor = world.users[Role.AUDITOR]
        for user_id in (inactive.id, without_access.id, auditor.id, uuid.uuid4()):
            response = world.clients[Role.ADMIN].put(
                f"{ISSUES}/{issue.id}/assignee", json={"user_id": str(user_id)}
            )
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "invalid_assignee"

    def test_only_people_who_can_work_on_it_are_offered(self, world: World) -> None:
        issue = make_issue(world.db, world.run)

        def offered(role: Role) -> set[str]:
            body = world.clients[role].get(f"{ISSUES}/{issue.id}").json()
            return {person["id"] for person in body["assignees"]}

        able = (Role.ADMIN, Role.SAP_CONSULTANT, Role.DATA_STEWARD, Role.REVIEWER)
        assert offered(Role.DATA_STEWARD) == {str(world.users[role].id) for role in able}
        assert offered(Role.AUDITOR) == set()

    def test_withdrawn_access_ends_the_assignment(self, world: World) -> None:
        reviewer, consultant = world.users[Role.REVIEWER], world.users[Role.SAP_CONSULTANT]
        first, second = make_issue(world.db, world.run), make_issue(world.db, world.run, entity_id="BP-2")
        first.assigned_to, second.assigned_to = reviewer.id, consultant.id
        world.db.commit()
        steward = world.clients[Role.DATA_STEWARD]
        url = f"/api/v1/datasets/{world.dataset.id}/access"
        assert steward.put(url, json={"user_ids": []}).status_code == 200
        assert steward.get(f"{ISSUES}/{first.id}").json()["assigned_to"] is None
        assert steward.get(f"{ISSUES}/{second.id}").json()["assigned_to"]["id"] == str(consultant.id), (
            "consultants see every data set"
        )
        event = world.db.scalars(select(AuditEvent).where(AuditEvent.action == "dataset.shared")).one()
        assert event.details["assignments_removed"] == 1


def test_empty_comment_is_refused(world: World) -> None:
    issue = make_issue(world.db, world.run)
    for body in ("", "  \n "):
        response = world.clients[Role.REVIEWER].post(f"{ISSUES}/{issue.id}/comments", json={"body": body})
        assert response.status_code == 422


def test_issue_keeps_the_rule_version_it_was_found_with(world: World) -> None:
    seed_rule(world.db, "DQ-013", configuration={"scope": "dataset"})
    issue = make_issue(world.db, world.run, rule_code="DQ-013")
    admin = world.clients[Role.ADMIN]
    changed = admin.patch("/api/v1/rules/DQ-013", json={"configuration": {"scope": "division"}})
    assert changed.json()["rule_version"] == 2
    detail = admin.get(f"{ISSUES}/{issue.id}").json()
    assert (detail["rule_version"], detail["rule_configuration"]) == (1, {"scope": "dataset"})


def test_no_personal_data_in_the_audit_trail(world: World) -> None:
    issue = make_issue(world.db, world.run, field="last_name")
    steward = world.clients[Role.DATA_STEWARD]
    body = {"field": "last_name", "new_value": "Beispiel", "reason": "Heirat"}
    assert steward.post(f"{ISSUES}/{issue.id}/proposals", json=body).status_code == 200
    trail = " ".join(str(d) for d in world.db.scalars(select(AuditEvent.details)))
    assert "last_name" in trail
    for value in ("Beispiel", "Musterfrau", "Heirat"):
        assert value not in trail
    assert len(world.db.scalars(select(CorrectionProposal)).all()) == 1
    assert world.db.scalars(select(Dataset.id)).all() == [world.dataset.id]
