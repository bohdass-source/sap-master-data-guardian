import csv
import hashlib
import io
import json
import re
import zipfile
from typing import Any

import pytest
from app.domain.enums import DuplicateStatus, EntityType, IssueStatus, MatchMethod, Role
from app.models import AssessmentRun, DatasetAccess, DuplicateCandidate, MappingProfile, QualityIssue
from app.schemas.reports import EXPORT_NOTICE
from openpyxl import load_workbook
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from tests.integration.conftest import SECRET_NAME, Assessed

from api_factories import make_issue

URL = "/api/v1/reports"


def generate(
    client: Any, assessed: Assessed, report_type: str, report_format: str, **extra: Any
) -> dict[str, Any]:
    body = {
        "report_type": report_type, "report_format": report_format, "run_id": str(assessed.run_id),
        "snapshot_id": str(assessed.snapshot.id), **extra,
    }  # fmt: skip
    response = client.post(f"{URL}/generate", json=body)
    assert response.status_code == 201, response.text
    created = response.json()
    file = client.get(f"{URL}/{created['id']}/download")
    assert file.status_code == 200
    assert hashlib.sha256(file.content).hexdigest() == created["sha256"]
    assert f'filename="{created["filename"]}"' in file.headers["content-disposition"]
    return created | {"content": file.content, "headers": file.headers}


@pytest.fixture
def owner(anonymous: Any, assessed: Assessed) -> Any:
    return anonymous.login("owner")


@pytest.mark.parametrize("fmt", ["html", "xlsx", "json", "csv"])
def test_quality_report_carries_notice_and_real_numbers(owner: Any, assessed: Assessed, fmt: str) -> None:
    run = owner.get(f"/api/v1/assessments/{assessed.run_id}").json()
    content = generate(owner, assessed, "data_quality_report", fmt)["content"]
    total = run["metrics"]["issues_total"]
    assert total > 0
    if fmt == "html":
        text = content.decode()
        assert EXPORT_NOTICE in text
        assert "Datenqualitätsprüfung abgeschlossen" in text
        assert f"<dt>Befunde gesamt</dt><dd>{total}</dd>" in text
        assert "<script" not in text
    elif fmt == "json":
        data = json.loads(content)
        assert data["notice"] == EXPORT_NOTICE
        assert data["info"]["Befunde gesamt"] == total
        assert sum(r["Befunde"] for r in data["tables"]["Regeln"]) == total
    elif fmt == "xlsx":
        sheet = load_workbook(io.BytesIO(content))["Hinweise"]
        assert sheet["A1"].value == EXPORT_NOTICE
    else:
        archive = zipfile.ZipFile(io.BytesIO(content))
        assert EXPORT_NOTICE in archive.read("HINWEIS.txt").decode("utf-8-sig")
        assert "Regeln.csv" in archive.namelist()


def test_reports_never_contain_personal_values_by_default(owner: Any, assessed: Assessed) -> None:
    for kind, fmt in (("data_quality_report", "html"), ("issues_report", "json"), ("data_export", "json")):
        assert SECRET_NAME not in generate(owner, assessed, kind, fmt)["content"].decode()


def test_unmasked_export_is_explicit_and_formula_safe(owner: Any, assessed: Assessed) -> None:
    created = generate(
        owner, assessed, "data_export", "csv", include_pii=True, entity_types=["business_partners"]
    )
    archive = zipfile.ZipFile(io.BytesIO(created["content"]))
    text = archive.read("business_partners.csv").decode("utf-8-sig")
    row = next(csv.DictReader(io.StringIO(text), delimiter=";"))
    assert row["last_name"] == SECRET_NAME
    assert row["street"] == "'=1+1"

    book = generate(owner, assessed, "data_export", "xlsx", include_pii=True)["content"]
    cells = [c for r in load_workbook(io.BytesIO(book))["business_partners"].iter_rows() for c in r]
    assert all(c.data_type != "f" for c in cells)


def test_export_shows_check_state_per_record(owner: Any, assessed: Assessed) -> None:
    data = json.loads(generate(owner, assessed, "data_export", "json")["content"])
    accounts = {r["account_number"]: r["Prüfstatus"] for r in data["tables"]["contract_accounts"]}
    assert accounts["VK2"] == "Blockierender Befund"


def test_only_validated_mappings_rename_columns(owner: Any, assessed: Assessed, db: Session) -> None:
    profile = db.scalars(select(MappingProfile)).one()
    entries = [
        {"entity_type": "contract_accounts", "source_field": "currency", "target_object": "O",
         "target_field": "ZIEL_WAEHRUNG", "status": "validated"},
        {"entity_type": "contract_accounts", "source_field": "payment_terms", "target_object": "O",
         "target_field": "ZIEL_ZAHLUNG", "status": "mapped"},
        {"entity_type": "contract_accounts", "source_field": "partner_number", "target_object": "O",
         "target_field": "account_number", "status": "validated"},  # would collide with the key column
    ]  # fmt: skip
    changed = owner.patch(f"/api/v1/migration/mappings/{profile.id}", json={"entries": entries})
    assert changed.status_code == 200, changed.text
    data = json.loads(
        generate(owner, assessed, "data_export", "json", mapping_profile_id=str(profile.id))["content"]
    )
    row = data["tables"]["contract_accounts"][0]
    assert row["ZIEL_WAEHRUNG"] == "EUR"
    assert {"payment_terms", "partner_number", "account_number"} <= set(row)


def test_roles_and_foreign_users(client_for: Any, owner: Any, assessed: Assessed, db: Session) -> None:
    pii = generate(owner, assessed, "data_export", "json", include_pii=True)
    body = {"report_type": "issues_report", "report_format": "csv", "run_id": str(assessed.run_id)}

    stranger = client_for(Role.REVIEWER, "stranger")
    assert stranger.get(URL).json()["total"] == 0
    assert stranger.get(f"{URL}/{pii['id']}/download").status_code == 404
    assert stranger.post(f"{URL}/generate", json=body).status_code == 404

    colleague = client_for(Role.EMPLOYEE, "colleague")
    user_id = colleague.get("/api/v1/auth/me").json()["id"]
    db.add(DatasetAccess(dataset_id=assessed.dataset.id, user_id=user_id))
    db.commit()
    assert colleague.get(URL).json()["total"] == 1
    # Sees that the report exists, but may not open unmasked personal data or create such an export.
    assert colleague.get(f"{URL}/{pii['id']}/download").status_code == 403
    denied = body | {
        "report_type": "data_export",
        "snapshot_id": str(assessed.snapshot.id),
        "include_pii": True,
    }
    assert colleague.post(f"{URL}/generate", json=denied).status_code == 403
    assert colleague.delete(f"{URL}/{pii['id']}").status_code == 403

    auditor = client_for(Role.AUDITOR)
    assert auditor.get(URL).json()["total"] == 1
    assert auditor.post(f"{URL}/generate", json=body).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"report_type": "data_quality_report", "report_format": "html"},  # no run
        {"report_type": "mapping_report", "report_format": "csv", "snapshot_id": "SNAPSHOT"},  # no mapping
        {"report_type": "data_export", "report_format": "html", "snapshot_id": "SNAPSHOT"},
    ],
)
def test_incomplete_requests_are_rejected(owner: Any, assessed: Assessed, body: dict[str, str]) -> None:
    body = {k: v.replace("SNAPSHOT", str(assessed.snapshot.id)) for k, v in body.items()}
    assert owner.post(f"{URL}/generate", json=body).status_code == 422


def test_mapping_report_and_validation(owner: Any, assessed: Assessed, db: Session) -> None:
    profile = db.scalars(select(MappingProfile)).one()
    text = generate(owner, assessed, "mapping_report", "csv", mapping_profile_id=str(profile.id))["content"]
    assert EXPORT_NOTICE in text.decode("utf-8-sig").splitlines()[0]
    url = f"/api/v1/migration/mappings/{profile.id}"
    base = {"entity_type": "contracts", "source_field": "division"}
    for bad in (
        [base | {"source_field": "gibt_es_nicht"}],
        [base, base],
        [base | {"status": "validated"}],  # no target
    ):
        assert owner.patch(url, json={"entries": bad}).status_code == 422


def _status_of(owner: Any, assessed: Assessed, account: str) -> str:
    data = json.loads(generate(owner, assessed, "data_export", "json")["content"])
    states = {r["account_number"]: r["Prüfstatus"] for r in data["tables"]["contract_accounts"]}
    return str(states[account])


@pytest.mark.parametrize(
    ("status", "listed", "state"),
    [
        (IssueStatus.REJECTED, True, "Blockierender Befund"),
        (IssueStatus.APPROVED, True, "Blockierender Befund"),
        (IssueStatus.WAIVED, False, "Mit Befund"),
        (IssueStatus.FALSE_POSITIVE, False, "Ohne Befund"),
    ],
)
def test_reports_and_readiness_agree_on_blocking_findings(
    owner: Any, assessed: Assessed, db: Session, status: IssueStatus, listed: bool, state: str
) -> None:
    db.execute(
        update(QualityIssue).where(QualityIssue.run_id == assessed.run_id).values(status=IssueStatus.WAIVED)
    )
    db.execute(
        update(QualityIssue)
        .where(QualityIssue.run_id == assessed.run_id, QualityIssue.rule_code == "DQ-003")
        .values(status=status)
    )
    db.execute(
        delete(QualityIssue).where(QualityIssue.entity_id == "VK2", QualityIssue.rule_code != "DQ-003")
    )
    db.commit()
    readiness = owner.get(f"/api/v1/migration/readiness?dataset_id={assessed.dataset.id}").json()
    report = json.loads(generate(owner, assessed, "data_quality_report", "json")["content"])
    rows = report["tables"]["Blockierend"]
    assert len(rows) == readiness["after_review"]["open_blocking_issues"] == int(listed)
    assert _status_of(owner, assessed, "VK2") == state


def test_export_follows_the_decision_about_a_pair(owner: Any, assessed: Assessed, db: Session) -> None:
    db.execute(delete(QualityIssue).where(QualityIssue.run_id == assessed.run_id))
    run = db.get(AssessmentRun, assessed.run_id)
    assert run is not None
    issue = make_issue(db, run, rule_code="DQ-002", entity_type=EntityType.CONTRACT_ACCOUNT, entity_id="VK1")
    issue.evidence = {"other_record": "VK2"}
    issue.blocking = False
    pair = DuplicateCandidate(
        run_id=run.id, dataset_id=run.dataset_id, snapshot_id=run.snapshot_id,
        entity_type=EntityType.CONTRACT_ACCOUNT, key_a="VK1", key_b="VK2", score=90,
        method=MatchMethod.FUZZY, components=[], blocking_keys=[],
    )  # fmt: skip
    db.add(pair)
    db.commit()
    assert {_status_of(owner, assessed, key) for key in ("VK1", "VK2")} == {"Mit Befund"}
    pair.status = DuplicateStatus.NOT_DUPLICATE
    db.commit()
    assert {_status_of(owner, assessed, key) for key in ("VK1", "VK2")} == {"Ohne Befund"}


def test_column_names_of_an_export_stay_unique_and_formula_safe(
    owner: Any, assessed: Assessed, db: Session
) -> None:
    def entry(source: str, target: str) -> dict[str, str]:
        return {"entity_type": "contract_accounts", "source_field": source, "target_object": "O",
                "target_field": target, "status": "validated"}  # fmt: skip

    profile = db.scalars(select(MappingProfile)).one()
    entries = [
        entry("payment_terms", "ZT"), entry("dunning_procedure", "ZT"), entry("currency", "payment_terms"),
        entry("account_category", '=HYPERLINK("http://example.org")'),
    ]  # fmt: skip
    assert owner.patch(f"/api/v1/migration/mappings/{profile.id}", json={"entries": entries}).is_success
    extra = {"mapping_profile_id": str(profile.id), "entity_types": ["contract_accounts"]}
    row = json.loads(generate(owner, assessed, "data_export", "json", **extra)["content"])["tables"][
        "contract_accounts"
    ][0]
    assert (row["payment_terms"], row["currency"]) == ("Z014", "EUR")

    content = generate(owner, assessed, "data_export", "csv", **extra)["content"]
    text = zipfile.ZipFile(io.BytesIO(content)).read("contract_accounts.csv").decode("utf-8-sig")
    header = next(csv.reader(io.StringIO(text), delimiter=";"))
    assert not any(name.startswith("=") for name in header)


def test_csv_and_names_are_german(owner: Any, assessed: Assessed) -> None:
    archive = zipfile.ZipFile(io.BytesIO(generate(owner, assessed, "data_quality_report", "csv")["content"]))
    notes = archive.read("HINWEIS.txt").decode("utf-8-sig")
    assert re.search(r"Synthetische Daten: (Ja|Nein)", notes)
    assert re.search(r"Migrationsprofil: [A-ZÄÖÜ]", notes), "the name, not the code"
    weights = archive.read("Score.csv").decode("utf-8-sig")
    assert re.search(r";\d+,\d+;", weights)
    findings = generate(owner, assessed, "issues_report", "csv")["content"].decode("utf-8-sig")
    assert ";Ja;" in findings or ";Nein;" in findings
    assert ";False;" not in findings
