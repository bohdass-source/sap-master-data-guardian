import json
import re
from typing import Any

import httpx
import pytest
from app.core.config import Settings
from app.demo.generator import REFERENCE_DATE, generate_corrupted
from app.domain.catalog import CATALOG, pii_fields
from app.domain.enums import AIProvider, EntityType, Role, SnapshotKind
from app.models import AIGeneration, Dataset, MigrationProfile, QualityIssue
from app.repositories.snapshots import create_snapshot
from app.schemas.assessments import AssessmentCreate
from app.services import ai_assistant
from app.services.assessments import request_assessment
from app.services.reference_data import sync_reference_data
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from tests.integration.conftest import SECRET_NAME, Assessed


@pytest.fixture
def issue(db: Session, assessed: Assessed) -> QualityIssue:
    return db.scalars(
        select(QualityIssue).where(QualityIssue.run_id == assessed.run_id, QualityIssue.rule_code == "DQ-003")
    ).one()


def test_offline_explanation_cites_stored_facts(anonymous: Any, issue: QualityIssue, db: Session) -> None:
    client = anonymous.login("owner")
    body = {"issue_id": str(issue.id), "question": "Warum ist dieser Datensatz kritisch?"}
    response = client.post("/api/v1/ai/explain-issue", json=body)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["meta"]["is_language_model"] is False
    assert data["meta"]["question_answered"] is False
    assert set(data["result"]["cited_facts"]) <= {f["id"] for f in data["facts"]}
    assert any("DQ-003" in f["value"] for f in data["facts"])
    stored = db.scalars(select(AIGeneration)).one()
    assert stored.provider is AIProvider.OFFLINE
    assert len(stored.prompt_sha256) == 64


def test_generation_does_not_change_findings_or_master_data(
    anonymous: Any, issue: QualityIssue, db: Session
) -> None:
    client = anonymous.login("owner")
    before = (issue.status, issue.description, db.scalar(select(func.count()).select_from(QualityIssue)))
    for path in ("explain-issue", "ticket-draft"):
        assert client.post(f"/api/v1/ai/{path}", json={"issue_id": str(issue.id)}).status_code == 200
    db.expire_all()
    assert before == (
        issue.status,
        issue.description,
        db.scalar(select(func.count()).select_from(QualityIssue)),
    )


def test_model_failure_falls_back_visibly(db: Session, assessed: Assessed, issue: QualityIssue) -> None:
    prompts: list[str] = []

    def broken(request: httpx.Request) -> httpx.Response:
        prompts.append(request.content.decode())
        return httpx.Response(200, json={"message": {"content": "{}"}})

    settings = Settings(_env_file=None, environment="test", ai_provider="ollama")  # type: ignore[call-arg]
    result = ai_assistant.explain_issue(
        db, assessed.owner, settings, issue.id, None, httpx.MockTransport(broken)
    )
    assert result.meta.provider is AIProvider.OFFLINE
    assert result.meta.fallback_reason
    assert SECRET_NAME not in prompts[0]


def test_external_provider_receives_no_business_keys(
    db: Session, assessed: Assessed, issue: QualityIssue
) -> None:
    prompts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        prompts.append(json.loads(request.content)["input"])
        return httpx.Response(500)

    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, environment="test", ai_provider="openai", ai_allow_external=True,
        openai_api_key="k", openai_model="m",
    )  # fmt: skip
    ai_assistant.draft_ticket(db, assessed.owner, settings, issue.id, httpx.MockTransport(handler))
    assert "VK2" not in prompts[0]
    assert "FEHLT" not in prompts[0]


def test_no_rule_leaks_a_business_key_or_personal_data(db: Session, make_user: Any) -> None:
    """One finding of every rule of the demo data, sent to an external provider."""
    owner = make_user(Role.ADMIN, "demo_owner")
    sync_reference_data(db)
    records = generate_corrupted()[0]
    dataset = Dataset(name="Demo", owner_id=owner.id, is_synthetic=True)
    db.add(dataset)
    db.flush()
    snapshot = create_snapshot(db, dataset, kind=SnapshotKind.IMPORT, created_by=owner, new_records=records)
    db.commit()
    profile = db.scalars(
        select(MigrationProfile).where(MigrationProfile.code == "selected_master_data_transfer")
    ).one()
    payload = AssessmentCreate(snapshot_id=snapshot.id, profile_id=profile.id, as_of_date=REFERENCE_DATE)
    run = request_assessment(db, owner, payload)
    issues = db.scalars(
        select(QualityIssue)
        .where(QualityIssue.run_id == run.id)
        .distinct(QualityIssue.rule_code)
        .order_by(QualityIssue.rule_code)
    ).all()
    assert len(issues) == 20

    prompts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        prompts.append(json.loads(request.content)["input"])
        return httpx.Response(500)

    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, environment="test", ai_provider="openai", ai_allow_external=True,
        openai_api_key="k", openai_model="m",
    )  # fmt: skip
    for found in issues:
        ai_assistant.draft_ticket(db, owner, settings, found.id, httpx.MockTransport(handler))
    assert len(prompts) == 20

    secrets = {
        str(row[name])
        for entity_type, rows in records.items()
        for name in (CATALOG[entity_type].key, *(pii_fields(entity_type) - {"partner_type"}))
        for row in rows
        if row.get(name) and len(str(row[name])) > 4
    }
    for found, prompt in zip(issues, prompts, strict=True):
        leaked = [s for s in secrets if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", prompt)]
        assert not leaked, (found.rule_code, leaked)


def test_dependent_records_include_pod_assignments(db: Session, make_user: Any) -> None:
    owner = make_user(Role.ADMIN, "zaehler")
    dataset = Dataset(name="PoD", owner_id=owner.id, is_synthetic=True)
    db.add(dataset)
    db.flush()
    pods = [
        {"assignment_key": "1", "pod_key": "P1", "market_object_type": "MALO", "market_object_key": "X1"},
        {"assignment_key": "2", "pod_key": "P1", "market_object_type": "MELO", "market_object_key": "X1"},
    ]
    new = {EntityType.POD_ASSIGNMENT: pods}
    snapshot = create_snapshot(db, dataset, kind=SnapshotKind.IMPORT, created_by=owner, new_records=new)
    for parent in (EntityType.MARKET_LOCATION, EntityType.METERING_LOCATION):
        counts = ai_assistant.count_children(db, snapshot.id, parent, ["X1"])
        assert counts == {EntityType.POD_ASSIGNMENT: 1}


def test_summary_and_priorities_use_run_numbers(anonymous: Any, assessed: Assessed) -> None:
    client = anonymous.login("owner")
    metrics = client.get(f"/api/v1/assessments/{assessed.run_id}").json()["metrics"]
    summary = client.post("/api/v1/ai/summarize", json={"run_id": str(assessed.run_id)}).json()
    assert f"{metrics['issues_total']} Befunde" in summary["result"]["summary"]
    items = client.get("/api/v1/ai/priorities", params={"run_id": str(assessed.run_id)}).json()["items"]
    assert [i["rank"] for i in items] == list(range(1, len(items) + 1))
    assert sum(i["findings"] for i in items) == metrics["issues_total"]


def test_access(client_for: Any, issue: QualityIssue) -> None:
    body = {"issue_id": str(issue.id)}
    assert client_for(Role.REVIEWER).post("/api/v1/ai/explain-issue", json=body).status_code == 404
    assert client_for(Role.AUDITOR).post("/api/v1/ai/explain-issue", json=body).status_code == 403
