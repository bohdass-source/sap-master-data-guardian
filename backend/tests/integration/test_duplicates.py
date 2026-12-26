from collections.abc import Callable
from typing import Any

import pytest
from app.domain.enums import DuplicateStatus, EntityType, Role
from app.models import AssessmentRun, AuditEvent, ReviewDecision, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from api_factories import make_dataset, make_duplicate, make_run, share
from conftest import ApiClient

DUPLICATES = "/api/v1/duplicates"
Clients = dict[Role, ApiClient]


@pytest.fixture
def clients(client_for: Callable[..., ApiClient], db: Session) -> Clients:
    return {role: client_for(role) for role in Role}


@pytest.fixture
def run(clients: Clients, db: Session) -> AssessmentRun:
    users = {u.role: u for u in db.scalars(select(User))}
    dataset, snapshot = make_dataset(db, users[Role.DATA_STEWARD])
    share(db, dataset, users[Role.SAP_CONSULTANT], users[Role.REVIEWER])
    return make_run(db, snapshot)


def test_labels_are_masked_without_permission(clients: Clients, run: AssessmentRun, db: Session) -> None:
    make_duplicate(db, run)
    shown = clients[Role.REVIEWER].get(DUPLICATES).json()["items"][0]
    assert shown["label_a"] == "Erika Musterfrau, Hafenweg 12, 2045 Hamburg"
    assert shown["matching_fields"] == ["name", "city"]
    for role in (Role.SAP_CONSULTANT, Role.AUDITOR):
        hidden = clients[role].get(DUPLICATES).json()["items"][0]
        assert hidden["label_a"] == "E••• M•••, H••• 1•••, 2045 Hamburg"
        assert (hidden["key_a"], hidden["key_b"]) == ("BP-1", "BP-2")


def test_detail_masks_components_and_records(clients: Clients, run: AssessmentRun, db: Session) -> None:
    candidate = make_duplicate(db, run)
    url = f"{DUPLICATES}/{candidate.id}"
    response = clients[Role.SAP_CONSULTANT].get(url)
    detail = response.json()
    assert "Musterfrau" not in response.text
    assert "erika@example.org" not in response.text
    values = {c["field"]: (c["value_a"], c["value_b"]) for c in detail["components"]}
    assert values == {"name": ("E•••", "E•••"), "city": ("Hamburg", "Hamburg"), "email": ("e•••", None)}
    assert detail["allowed_transitions"] == []
    assert "keine Wahrscheinlichkeit" in detail["notice_de"]
    assert "nichts automatisch zusammengeführt" in detail["notice_de"]

    full = clients[Role.REVIEWER].get(url).json()
    assert full["components"][0]["value_a"] == "Erika Musterfrau"
    assert full["record_b"]["first_name"] == "Erica"
    assert full["allowed_transitions"] == ["in_review"]


def test_labels_of_other_entities_and_missing_records(
    clients: Clients, run: AssessmentRun, db: Session
) -> None:
    make_duplicate(db, run, "GE-1", "GE-2", entity_type=EntityType.DEVICE)
    item = clients[Role.REVIEWER].get(DUPLICATES).json()["items"][0]
    assert (item["label_a"], item["label_b"]) == ("S-1", "GE-2")


def test_filters_and_sorting(clients: Clients, run: AssessmentRun, db: Session) -> None:
    make_duplicate(db, run, "BP-1", "BP-2", 93.5)
    make_duplicate(db, run, "BP-1", "BP-3", 71, status=DuplicateStatus.IN_REVIEW)
    make_duplicate(db, run, "GE-1", "GE-2", 85, entity_type=EntityType.DEVICE)
    client = clients[Role.REVIEWER]

    def scores(**params: object) -> list[float]:
        response = client.get(DUPLICATES, params=params)
        assert response.json()["total"] == len(response.json()["items"])
        return [i["score"] for i in response.json()["items"]]

    assert scores() == [93.5, 85, 71]
    assert scores(order="asc") == [71, 85, 93.5]
    assert scores(min_score=85) == [93.5, 85]
    assert scores(status="in_review") == [71]
    assert scores(entity_type="devices") == [85]
    assert scores(run_id=run.id) == [93.5, 85, 71]
    newer = make_run(
        db, make_dataset(db, db.scalars(select(User).where(User.username == "reviewer")).one())[1]
    )
    make_duplicate(db, newer, score=60)
    assert scores(dataset_id=run.dataset_id) == [93.5, 85, 71]
    assert scores(dataset_id=newer.dataset_id) == [60]
    assert client.get(DUPLICATES, params={"min_score": 101}).status_code == 422


def test_review(clients: Clients, run: AssessmentRun, db: Session) -> None:
    candidate = make_duplicate(db, run)
    url = f"{DUPLICATES}/{candidate.id}/review"

    def review(status: str, comment: str = "", role: Role = Role.DATA_STEWARD) -> tuple[int, dict[str, Any]]:
        response = clients[role].post(url, json={"status": status, "comment": comment})
        return response.status_code, response.json()

    assert review("confirmed_duplicate", "Gleiche Person")[1]["error"]["code"] == "invalid_transition"
    assert review("in_review", role=Role.SAP_CONSULTANT)[0] == 403
    assert review("in_review")[1]["allowed_transitions"] == ["confirmed_duplicate", "not_duplicate"]
    for target in ("confirmed_duplicate", "not_duplicate"):
        assert review(target, " ")[1]["error"]["code"] == "comment_required"
    status, body = review("not_duplicate", "Zwillinge", Role.REVIEWER)
    assert (status, body["status"]) == (200, "not_duplicate")
    assert body["reviewed_at"] is not None
    assert body["decisions"][-1]["comment"] == "Zwillinge"
    assert body["decisions"][-1]["decided_by"]["display_name"] == "Reviewer"
    assert review("in_review")[1]["reviewed_at"] is None
    assert review("confirmed_duplicate", "Doch dieselbe Person")[0] == 200
    assert review("resolved")[1]["allowed_transitions"] == []
    assert review("in_review")[0] == 409

    assert len(db.scalars(select(ReviewDecision)).all()) == 5
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "duplicate.status_changed")).all()
    assert events[1].details == {"from_status": "in_review", "to_status": "not_duplicate"}
