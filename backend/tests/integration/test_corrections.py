import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import pytest
from app.core.db import session_scope
from app.core.errors import ConflictError
from app.domain.enums import EntityType, IssueStatus, ProposalStatus, Role
from app.models import (
    ENTITY_MODELS,
    AuditEvent,
    CorrectionProposal,
    DatasetSnapshot,
    MigrationProfile,
    QualityIssue,
    ReviewDecision,
    User,
)
from app.repositories.snapshots import get_record
from app.schemas.issues import ApplyCorrections
from app.services import corrections
from app.services.reference_data import sync_reference_data
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from api_factories import add_snapshot, make_dataset, make_issue, make_proposal, make_run, share
from conftest import ApiClient

ClientFor = Callable[..., ApiClient]
BP = EntityType.BUSINESS_PARTNER


class World:
    def __init__(self, db: Session, client_for: ClientFor) -> None:
        self.db = db
        self.steward = client_for(Role.DATA_STEWARD)
        self.reviewer = client_for(Role.REVIEWER)
        self.admin = client_for(Role.ADMIN)
        self.users = {u.role: u for u in db.scalars(select(User))}
        self.dataset, self.snapshot = make_dataset(db, self.users[Role.DATA_STEWARD])
        share(db, self.dataset, self.users[Role.REVIEWER])
        self.run = make_run(db, self.snapshot)

    def propose(
        self, issue: QualityIssue, client: ApiClient | None = None, **body: object
    ) -> tuple[int, dict[str, Any]]:
        payload = {"field": "postal_code", "new_value": "20457", "reason": "Laut Vertrag"} | body
        response = (client or self.steward).post(f"/api/v1/quality/issues/{issue.id}/proposals", json=payload)
        return response.status_code, response.json()

    def decide(
        self, proposal_id: object, decision: str, comment: str = "Grund", client: ApiClient | None = None
    ) -> tuple[int, dict[str, Any]]:
        response = (client or self.reviewer).post(
            f"/api/v1/quality/proposals/{proposal_id}/decision",
            json={"decision": decision, "comment": comment},
        )
        body = response.json()
        if response.status_code == 200 and body["issue_id"]:
            body = self.reviewer.get(f"/api/v1/quality/issues/{body['issue_id']}").json()
        return response.status_code, body

    def apply(self, snapshot: DatasetSnapshot, client: ApiClient | None = None) -> tuple[int, dict[str, Any]]:
        response = (client or self.steward).post(
            f"/api/v1/datasets/{self.dataset.id}/corrections/apply",
            json={"snapshot_id": str(snapshot.id), "label": "Bereinigt"},
        )
        return response.status_code, response.json()

    def content(self, snapshot: DatasetSnapshot) -> dict[str, list[str]]:
        """Every column of every row of a snapshot, exactly as PostgreSQL prints it."""
        query = "SELECT t::text FROM {} t WHERE snapshot_id = :id ORDER BY id"
        with session_scope() as session:
            return {
                model.__tablename__: list(
                    session.scalars(
                        text(query.format(model.__tablename__)),
                        {"id": snapshot.id},
                    )
                )
                for model in ENTITY_MODELS.values()
            }


@pytest.fixture
def world(db: Session, client_for: ClientFor) -> World:
    return World(db, client_for)


class TestPropose:
    def test_proposal_starts_the_review(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        status, body = world.propose(issue, new_value="  20457 ")
        assert (status, body["status"]) == (200, "in_review")
        proposal = body["proposals"][0]
        assert (proposal["old_value"], proposal["new_value"], proposal["status"]) == (
            "2045",
            "20457",
            "proposed",
        )
        assert proposal["can_decide"] is False
        assert [e["action"] for e in body["timeline"]] == ["proposal.created", "issue.status_changed"]

    @pytest.mark.parametrize(
        ("entity_type", "entity_id", "field", "raw", "stored"),
        [
            (BP, "BP-1", "changed_on", "31.12.2025", "2025-12-31"),
            (BP, "BP-1", "changed_on", "2025-12-31", "2025-12-31"),
            (BP, "BP-1", "partner_type", "organization", "ORGANIZATION"),
            (BP, "BP-1", "city", " Bad\n Segeberg ", "Bad  Segeberg"),
            (BP, "BP-1", "last_name", "  ", None),
            (BP, "BP-1", "last_name", None, None),
            (EntityType.DEVICE, "GE-1", "register_count", "2", "2"),
            (EntityType.INSTALLATION, "AN-2", "valid_from", "2021-02-03", "2021-02-03"),
        ],
    )
    def test_values_are_normalised(
        self,
        world: World,
        entity_type: EntityType,
        entity_id: str,
        field: str,
        raw: str | None,
        stored: object,
    ) -> None:
        issue = make_issue(world.db, world.run, entity_type=entity_type, entity_id=entity_id, field=field)
        status, body = world.propose(issue, field=field, new_value=raw)
        assert status == 200, body
        assert body["proposals"][0]["new_value"] == stored

    @pytest.mark.parametrize(
        ("entity_type", "entity_id", "field", "raw"),
        [
            (BP, "BP-1", "gibt_es_nicht", "x"),
            (BP, "BP-1", "partner_number", "BP-9"),
            (BP, "BP-1", "id", "1"),
            (BP, "BP-1", "changed_on", "31.02.2025"),
            (BP, "BP-1", "changed_on", "gestern"),
            (BP, "BP-1", "partner_type", "FIRMA"),
            (BP, "BP-1", "country", "DEU"),
            (BP, "BP-1", "city", "Ham\x00burg"),
            (BP, "BP-1", "city", "x" * 81),
            (BP, "BP-1", "city", "Hamburg"),
            (BP, "BP-1", "phone", None),
            (EntityType.DEVICE, "GE-1", "register_count", "-1"),
            (EntityType.DEVICE, "GE-1", "register_count", "1,5"),
            (EntityType.DEVICE, "GE-1", "register_count", "99999999999"),
        ],
    )
    def test_invalid_values_are_refused(
        self, world: World, entity_type: EntityType, entity_id: str, field: str, raw: str | None
    ) -> None:
        issue = make_issue(world.db, world.run, entity_type=entity_type, entity_id=entity_id)
        status, body = world.propose(issue, field=field, new_value=raw)
        assert (status, body["error"]["code"]) == (422, "validation_failed")
        assert world.db.scalars(select(CorrectionProposal)).all() == []

    def test_only_open_issues_accept_proposals(self, world: World) -> None:
        for number, status in enumerate(s for s in IssueStatus if s not in ("open", "in_review")):
            issue = make_issue(world.db, world.run, status=status, rule_code=f"DQ-10{number}")
            assert world.propose(issue)[0] == 409, status

    def test_outdated_snapshot(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        add_snapshot(world.db, world.dataset, world.users[Role.DATA_STEWARD], world.snapshot)
        status, body = world.propose(issue)
        assert (status, body["error"]["code"]) == (409, "snapshot_outdated")

    def test_personal_values_are_masked_without_permission(self, world: World, client_for: ClientFor) -> None:
        issue = make_issue(world.db, world.run, field="last_name")
        world.propose(issue, field="last_name", new_value="Beispiel")
        employee = client_for(Role.EMPLOYEE)
        share(
            world.db, world.dataset, world.db.scalars(select(User).order_by(User.created_at.desc())).first()
        )
        url = f"/api/v1/quality/issues/{issue.id}"
        hidden = employee.get(url).json()["proposals"][0]
        assert (hidden["old_value"], hidden["new_value"]) == ("M•••", "B•••")
        shown = world.reviewer.get(url).json()["proposals"][0]
        assert (shown["old_value"], shown["new_value"]) == ("Musterfrau", "Beispiel")


class TestDecide:
    def test_approval_approves_the_issue(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        proposal_id = world.propose(issue)[1]["proposals"][0]["id"]
        assert world.reviewer.get(f"/api/v1/quality/issues/{issue.id}").json()["proposals"][0]["can_decide"]
        status, body = world.decide(proposal_id, "approved", "")
        assert (status, body["status"], body["proposals"][0]["status"]) == (200, "approved", "approved")
        assert body["reviewed_at"] is not None
        status, body = world.decide(proposal_id, "rejected")
        assert (status, body["error"]["code"]) == (409, "already_decided")

    def test_four_eyes_principle_applies_to_admins_too(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        proposal_id = world.propose(issue, client=world.admin)[1]["proposals"][0]["id"]
        for decision in ("approved", "rejected"):
            status, body = world.decide(proposal_id, decision, client=world.admin)
            assert (status, body["error"]["code"]) == (403, "four_eyes")
        assert world.decide(proposal_id, "approved")[0] == 200

    def test_stewards_cannot_decide(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        proposal_id = world.propose(issue, client=world.admin)[1]["proposals"][0]["id"]
        assert world.decide(proposal_id, "approved", client=world.steward)[0] == 403

    def test_rejecting_the_last_proposal_rejects_the_issue(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        first = world.propose(issue)[1]["proposals"][0]["id"]
        proposals = world.propose(issue, new_value="20459")[1]["proposals"]
        second = next(p["id"] for p in proposals if p["id"] != first)
        assert world.decide(first, "rejected", " ")[1]["error"]["code"] == "comment_required"
        assert world.decide(first, "rejected")[1]["status"] == "in_review"
        status, body = world.decide(second, "rejected", "Beide falsch")
        assert (status, body["status"]) == (200, "rejected")
        assert body["decisions"][-1]["comment"] == "Beide falsch"

    def test_rejecting_a_second_field_keeps_the_approved_issue(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        first = world.propose(issue)[1]["proposals"][0]["id"]
        proposals = world.propose(issue, field="house_number", new_value="13")[1]["proposals"]
        second = next(p["id"] for p in proposals if p["id"] != first)
        world.decide(first, "approved")
        assert world.decide(second, "rejected")[1]["status"] == "approved"

    def test_one_approved_proposal_per_field(self, world: World) -> None:
        first = make_issue(world.db, world.run)
        second = make_issue(world.db, world.run, rule_code="DQ-020")
        world.decide(world.propose(first)[1]["proposals"][0]["id"], "approved")
        other = world.propose(second, new_value="20459")[1]["proposals"][0]["id"]
        status, body = world.decide(other, "approved")
        assert (status, body["error"]["code"]) == (409, "field_already_approved")

    def test_unknown_proposal(self, world: World) -> None:
        assert world.decide(uuid.uuid4(), "approved")[0] == 404


class TestApply:
    def test_creates_a_corrected_snapshot_and_leaves_the_original_untouched(self, world: World) -> None:
        db = world.db
        postal = make_issue(db, world.run)
        changed_on = make_issue(db, world.run, entity_id="BP-2", field="changed_on")
        open_issue = make_issue(db, world.run, entity_id="BP-3")
        world.decide(world.propose(postal)[1]["proposals"][0]["id"], "approved")
        date_proposal = world.propose(changed_on, field="changed_on", new_value="01.06.2025")
        world.decide(date_proposal[1]["proposals"][0]["id"], "approved")
        world.propose(open_issue)  # not decided, must not be applied
        before = world.content(world.snapshot)

        status, body = world.apply(world.snapshot)
        assert (status, body["applied"], body["snapshot_version"]) == (200, 2, 2)
        assert world.content(world.snapshot) == before

        corrected = db.get_one(DatasetSnapshot, uuid.UUID(body["snapshot_id"]))
        assert (corrected.kind.value, corrected.parent_id, corrected.label) == (
            "corrected",
            world.snapshot.id,
            "Bereinigt",
        )
        assert corrected.record_counts == world.snapshot.record_counts
        for number, expected in (
            ("BP-1", {"postal_code": "20457"}),
            ("BP-2", {"changed_on": date(2025, 6, 1)}),
            ("BP-3", {}),
        ):
            original = get_record(db, world.snapshot.id, BP, number)
            assert original is not None
            assert get_record(db, corrected.id, BP, number) == original | expected

        db.expire_all()
        assert (postal.status, changed_on.status, open_issue.status) == ("resolved", "resolved", "in_review")
        assert postal.resolved_at is not None
        applied = db.scalars(select(CorrectionProposal).where(CorrectionProposal.status == "applied")).all()
        assert {p.applied_snapshot_id for p in applied} == {corrected.id}
        event = db.scalars(select(AuditEvent).where(AuditEvent.action == "snapshot.corrected")).one()
        assert event.details == {"version": 2, "parent_version": 1, "proposals": 2, "records": 2}
        detail = world.steward.get(f"/api/v1/quality/issues/{postal.id}").json()
        assert detail["decisions"][-1]["to_status"] == "resolved"
        assert detail["proposals"][0]["applied_snapshot_id"] == str(corrected.id)

    def test_two_corrections_of_one_record(self, world: World) -> None:
        for field, value, code in (("postal_code", "20457", "DQ-016"), ("last_name", None, "DQ-001")):
            issue = make_issue(world.db, world.run, field=field, rule_code=code)
            world.decide(
                world.propose(issue, field=field, new_value=value)[1]["proposals"][0]["id"], "approved"
            )
        body = world.apply(world.snapshot)[1]
        record = get_record(world.db, uuid.UUID(body["snapshot_id"]), BP, "BP-1")
        assert record is not None
        assert (record["postal_code"], record["last_name"], record["first_name"]) == ("20457", None, "Erika")

    def test_nothing_to_apply(self, world: World) -> None:
        world.propose(make_issue(world.db, world.run))
        status, body = world.apply(world.snapshot)
        assert (status, body["error"]["code"]) == (409, "nothing_to_apply")
        assert world.db.scalar(select(func.count()).select_from(DatasetSnapshot)) == 1

    def test_only_the_latest_snapshot(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        world.decide(world.propose(issue)[1]["proposals"][0]["id"], "approved")
        newer = add_snapshot(world.db, world.dataset, world.users[Role.DATA_STEWARD], world.snapshot)
        status, body = world.apply(world.snapshot)
        assert (status, body["error"]["code"]) == (409, "snapshot_outdated")
        assert world.apply(newer)[1]["error"]["code"] == "nothing_to_apply"

    def test_snapshot_of_another_dataset(self, world: World) -> None:
        _, other = make_dataset(world.db, world.users[Role.DATA_STEWARD], "Andere")
        assert world.apply(other)[0] == 404

    def test_old_value_must_match(self, world: World) -> None:
        issue = make_issue(world.db, world.run, status=IssueStatus.APPROVED)
        steward = world.users[Role.DATA_STEWARD]
        make_proposal(world.db, issue, steward, old_value="99999", status=ProposalStatus.APPROVED)
        status, body = world.apply(world.snapshot)
        assert (status, body["error"]["code"]) == (409, "old_value_mismatch")
        assert world.db.scalar(select(func.count()).select_from(DatasetSnapshot)) == 1

    def test_reopened_issue_is_not_applied(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        world.decide(world.propose(issue)[1]["proposals"][0]["id"], "approved")
        world.reviewer.post(f"/api/v1/quality/issues/{issue.id}/transition", json={"status": "in_review"})
        assert world.apply(world.snapshot)[1]["error"]["code"] == "nothing_to_apply"

    def test_parallel_requests_apply_once(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        world.decide(world.propose(issue)[1]["proposals"][0]["id"], "approved")
        steward_id = world.users[Role.DATA_STEWARD].id

        def run(_: int) -> bool:
            with session_scope() as session:
                user = session.get_one(User, steward_id)
                try:
                    payload = ApplyCorrections(snapshot_id=world.snapshot.id)
                    corrections.apply(session, user, world.dataset.id, payload)
                except ConflictError:
                    return False
                return True

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(run, range(2))) == [False, True]
        assert world.db.scalar(select(func.count()).select_from(DatasetSnapshot)) == 2

    def test_failure_leaves_no_trace(self, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
        issue = make_issue(world.db, world.run)
        world.decide(world.propose(issue)[1]["proposals"][0]["id"], "approved")
        decisions = world.db.scalar(select(func.count()).select_from(ReviewDecision))

        def fail(*_: object, **__: object) -> None:
            raise ConflictError("Fehler nach dem Anlegen der Datenversion")

        monkeypatch.setattr(corrections, "change_status", fail)
        assert world.apply(world.snapshot)[0] == 409
        assert world.db.scalar(select(func.count()).select_from(DatasetSnapshot)) == 1
        assert world.db.scalar(select(func.count()).select_from(ReviewDecision)) == decisions
        world.db.expire_all()
        assert issue.status is IssueStatus.APPROVED


def test_correction_is_proven_by_a_new_assessment(world: World, client_for: ClientFor) -> None:
    """Whole loop with the real rules: finding, proposal, approval, new version, new run."""
    db = world.db
    sync_reference_data(db)
    profile = db.scalars(
        select(MigrationProfile).where(MigrationProfile.code == "data_quality_assessment")
    ).one()

    def assess(snapshot_id: str) -> str:
        body = {"snapshot_id": snapshot_id, "profile_id": str(profile.id), "as_of_date": "2026-01-01"}
        run = world.admin.post("/api/v1/assessments", json=body)
        assert run.status_code == 202, run.text
        assert run.json()["status"] == "completed"
        return str(run.json()["id"])

    def postal_code_findings(run_id: str) -> list[dict[str, object]]:
        params = {"run_id": run_id, "rule_code": "DQ-016", "page_size": 200}
        items = world.steward.get("/api/v1/quality/issues", params=params).json()["items"]
        return [i for i in items if (i["entity_id"], i["field"]) == ("BP-1", "postal_code")]

    finding = postal_code_findings(assess(str(world.snapshot.id)))[0]
    issue = db.get_one(QualityIssue, uuid.UUID(str(finding["id"])))
    world.decide(world.propose(issue)[1]["proposals"][0]["id"], "approved")
    corrected = world.apply(world.snapshot)[1]["snapshot_id"]
    assert postal_code_findings(assess(corrected)) == []
    assert len(postal_code_findings(assess(str(world.snapshot.id)))) == 1, "the original still has it"

    dashboard = world.steward.get("/api/v1/dashboard").json()
    assert [p["snapshot_version"] for p in dashboard["trend"]] == [1, 1, 2, 1]


class TestRecordChanges:
    """Any record of the latest version can be changed, also without a finding."""

    def change(self, world: World, client: ApiClient | None = None, **body: object) -> Any:
        payload = {
            "snapshot_id": str(world.snapshot.id),
            "entity_type": BP,
            "entity_id": "BP-1",
            "field": "last_name",
            "new_value": "Beispiel",
            "reason": "Heirat",
        } | body
        return (client or world.steward).post("/api/v1/quality/proposals", json=payload)

    def listed(self, world: World, client: ApiClient | None = None, **params: object) -> list[dict[str, Any]]:
        params = {"dataset_id": str(world.dataset.id)} | params
        response = (client or world.reviewer).get("/api/v1/quality/proposals", params=params)
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        assert response.json()["total"] == len(items)
        return items

    def test_from_proposal_to_new_version(self, world: World) -> None:
        response = self.change(world)
        assert response.status_code == 201, response.text
        proposal = response.json()
        assert (proposal["issue_id"], proposal["old_value"], proposal["new_value"]) == (
            None,
            "Musterfrau",
            "Beispiel",
        )
        assert (proposal["can_decide"], proposal["snapshot_version"]) == (False, 1)
        assert self.listed(world)[0]["can_decide"] is True
        assert world.apply(world.snapshot)[1]["error"]["code"] == "nothing_to_apply"

        status, body = world.decide(proposal["id"], "approved", "")
        assert (status, body["status"], body["can_revoke"]) == (200, "approved", True)
        before = world.content(world.snapshot)
        status, body = world.apply(world.snapshot)
        assert (status, body["applied"], body["snapshot_version"]) == (200, 1, 2)
        assert world.content(world.snapshot) == before
        record = get_record(world.db, uuid.UUID(body["snapshot_id"]), BP, "BP-1")
        assert record is not None
        assert record["last_name"] == "Beispiel"
        assert self.listed(world, status="applied")[0]["applied_snapshot_id"] == body["snapshot_id"]

    def test_applied_together_with_a_finding(self, world: World) -> None:
        issue = make_issue(world.db, world.run)
        world.decide(world.propose(issue)[1]["proposals"][0]["id"], "approved")
        world.decide(self.change(world).json()["id"], "approved")
        assert {bool(p["issue_id"]) for p in self.listed(world, status="approved")} == {True, False}
        body = world.apply(world.snapshot)[1]
        assert body["applied"] == 2
        record = get_record(world.db, uuid.UUID(body["snapshot_id"]), BP, "BP-1")
        assert record is not None
        assert (record["last_name"], record["postal_code"]) == ("Beispiel", "20457")

    @pytest.mark.parametrize("role", [Role.ADMIN, Role.SAP_CONSULTANT])
    def test_nobody_decides_on_an_own_change(self, world: World, client_for: ClientFor, role: Role) -> None:
        client = world.admin if role is Role.ADMIN else client_for(role)
        proposal = self.change(world, client).json()
        for decision in ("approved", "rejected"):
            status, body = world.decide(proposal["id"], decision, client=client)
            assert (status, body["error"]["code"]) == (403, "four_eyes")
        assert world.decide(proposal["id"], "approved")[0] == 200
        status, body = world.decide(proposal["id"], "rejected", client=client)
        assert (status, body["error"]["code"]) == (403, "four_eyes")

    def test_approval_can_be_taken_back_until_it_is_applied(self, world: World) -> None:
        proposal_id = self.change(world).json()["id"]
        world.decide(proposal_id, "approved")
        assert world.decide(proposal_id, "approved")[1]["error"]["code"] == "already_decided"
        assert world.decide(proposal_id, "rejected", " ")[1]["error"]["code"] == "comment_required"
        status, body = world.decide(proposal_id, "rejected", "Doch nicht")
        assert (status, body["status"], body["can_revoke"]) == (200, "rejected", False)
        assert world.apply(world.snapshot)[1]["error"]["code"] == "nothing_to_apply"

        world.decide(self.change(world).json()["id"], "approved")
        world.apply(world.snapshot)
        applied = self.listed(world, status="applied")[0]["id"]
        assert world.decide(applied, "rejected")[1]["error"]["code"] == "already_decided"

    def test_one_approved_value_per_field(self, world: World) -> None:
        first, second = self.change(world).json(), self.change(world, new_value="Anders").json()
        world.decide(first["id"], "approved")
        assert world.decide(second["id"], "approved")[1]["error"]["code"] == "field_already_approved"

    @pytest.mark.parametrize(
        ("body", "status", "code"),
        [
            ({"field": "partner_number"}, 422, "validation_failed"),
            ({"field": "gibt_es_nicht"}, 422, "validation_failed"),
            ({"field": "changed_on", "new_value": "31.02.2025"}, 422, "validation_failed"),
            ({"new_value": "Musterfrau"}, 422, "validation_failed"),
            ({"reason": "  "}, 422, "validation_failed"),
            ({"entity_id": "BP-99"}, 409, "conflict"),
            ({"snapshot_id": str(uuid.uuid4())}, 404, "not_found"),
        ],
    )
    def test_invalid_changes(self, world: World, body: dict[str, object], status: int, code: str) -> None:
        response = self.change(world, **body)
        assert (response.status_code, response.json()["error"]["code"]) == (status, code)
        assert self.listed(world) == []

    def test_only_the_latest_version_can_be_changed(self, world: World) -> None:
        waiting = self.change(world).json()["id"]
        add_snapshot(world.db, world.dataset, world.users[Role.DATA_STEWARD], world.snapshot)
        assert self.change(world).json()["error"]["code"] == "snapshot_outdated"
        assert world.decide(waiting, "approved")[1]["error"]["code"] == "snapshot_outdated"
        assert world.decide(waiting, "rejected")[0] == 200

    def test_personal_values_stay_hidden(self, world: World, client_for: ClientFor) -> None:
        self.change(world, new_value="Geheimname")
        auditor = client_for(Role.AUDITOR)
        shown = self.listed(world, auditor)[0]
        assert (shown["old_value"], shown["new_value"], shown["can_decide"]) == ("M•••", "G•••", False)
        event = world.db.scalars(select(AuditEvent).where(AuditEvent.action == "proposal.created")).one()
        assert event.details == {
            "entity_type": "business_partners",
            "entity_id": "BP-1",
            "field": "last_name",
        }


@pytest.mark.parametrize(("value", "status"), [("AN-2", 200), ("AN-404", 422), ("GE-1", 422)])
def test_a_reference_must_point_to_an_existing_record(world: World, value: str, status: int) -> None:
    issue = make_issue(world.db, world.run, entity_type=EntityType.DEVICE, entity_id="GE-1")
    result, body = world.propose(issue, field="installation_number", new_value=value)
    assert result == status, body
    if status == 422:
        assert body["error"]["code"] == "reference_missing"
