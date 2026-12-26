"""Rows for API tests, created directly through the models (no import or assessment needed)."""

import hashlib
import itertools
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from app.core.clock import utcnow
from app.domain.enums import (
    DuplicateStatus,
    EntityType,
    ImportSource,
    ImportStatus,
    IssueStatus,
    MatchMethod,
    ReadinessStatus,
    ReportFormat,
    ReportType,
    RuleCategory,
    RunStatus,
    Severity,
    SnapshotKind,
)
from app.migration.readiness import ComponentKey
from app.models import (
    AssessmentRun,
    CorrectionProposal,
    Dataset,
    DatasetAccess,
    DatasetSnapshot,
    DuplicateCandidate,
    ImportJob,
    MigrationProfile,
    QualityIssue,
    QualityRule,
    Report,
    RuleVersion,
    User,
)
from app.repositories.snapshots import create_snapshot
from app.schemas.assessments import ReadinessResult, RunMetrics, ScoreComponent
from app.schemas.profiles import ProfileConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

BP = EntityType.BUSINESS_PARTNER
_counter = itertools.count(1)

RECORDS: dict[EntityType, list[dict[str, Any]]] = {
    BP: [
        {
            "partner_number": "BP-1",
            "partner_type": "PERSON",
            "first_name": "Erika",
            "last_name": "Musterfrau",
            "street": "Hafenweg",
            "house_number": "12",
            "postal_code": "2045",
            "city": "Hamburg",
            "country": "DE",
            "email": "erika@example.org",
            "changed_on": date(2025, 5, 1),
        },
        {
            "partner_number": "BP-2",
            "partner_type": "PERSON",
            "first_name": "Erica",
            "last_name": "Musterfrau",
            "street": "Hafenweg",
            "house_number": "12",
            "postal_code": "20457",
            "city": "Hamburg",
            "country": "DE",
        },
        {"partner_number": "BP-3", "partner_type": "ORGANIZATION", "organization_name": "Kaffee_Kontor 100%"},
    ],
    EntityType.INSTALLATION: [
        {"installation_number": "AN-1", "division": "STROM", "valid_from": date(2020, 1, 1)},
        {"installation_number": "AN-2", "division": "GAS"},
    ],
    EntityType.DEVICE: [{"device_number": "GE-1", "serial_number": "S-1"}],
}


def seed_rule(
    db: Session,
    code: str = "DQ-016",
    severity: Severity = Severity.MEDIUM,
    category: RuleCategory = RuleCategory.COMPLETENESS,
    configuration: Mapping[str, Any] | None = None,
) -> RuleVersion:
    """Rule with version 1, or its latest version when it exists already."""
    rule = db.scalar(select(QualityRule).where(QualityRule.rule_code == code))
    if rule is None:
        rule = QualityRule(
            rule_code=code,
            name_de=f"Regel {code}",
            description_de="Beschreibung",
            entity_types=[BP.value],
            category=category,
            remediation_guidance="Wert im Quellsystem prüfen.",
        )
        db.add(rule)
        db.flush()
        db.add(
            RuleVersion(
                rule_id=rule.id, version=1, severity=severity, configuration=dict(configuration or {})
            )
        )
        db.commit()
    return db.scalars(
        select(RuleVersion).where(RuleVersion.rule_id == rule.id, RuleVersion.version == rule.current_version)
    ).one()


def make_dataset(
    db: Session,
    owner: User,
    name: str = "Testdaten",
    records: Mapping[EntityType, Sequence[Mapping[str, Any]]] | None = None,
) -> tuple[Dataset, DatasetSnapshot]:
    dataset = Dataset(name=name, description="", owner_id=owner.id, is_synthetic=True)
    db.add(dataset)
    db.flush()
    snapshot = create_snapshot(
        db,
        dataset,
        kind=SnapshotKind.IMPORT,
        created_by=owner,
        label="Erstimport",
        new_records=RECORDS if records is None else records,
    )
    db.commit()
    return dataset, snapshot


def add_snapshot(db: Session, dataset: Dataset, owner: User, parent: DatasetSnapshot) -> DatasetSnapshot:
    snapshot = create_snapshot(db, dataset, kind=SnapshotKind.IMPORT, created_by=owner, parent=parent)
    db.commit()
    return snapshot


def share(db: Session, dataset: Dataset, *users: User) -> None:
    db.add_all(DatasetAccess(dataset_id=dataset.id, user_id=u.id) for u in users)
    db.commit()


def make_profile(db: Session, code: str = "test_profile", *, builtin: bool = False) -> MigrationProfile:
    profile = db.scalar(select(MigrationProfile).where(MigrationProfile.code == code))
    if profile is None:
        profile = MigrationProfile(
            code=code,
            name_de="Testprofil",
            description_de="",
            configuration=ProfileConfig(blocking_severities=[Severity.CRITICAL]).model_dump(mode="json"),
            is_builtin=builtin,
        )
        db.add(profile)
        db.commit()
    return profile


def metrics(**values: Any) -> dict[str, Any]:
    numbers = {
        "total_records": 6,
        "valid_records": 5,
        "invalid_records": 1,
        "duplicate_candidates": 0,
        "reference_violations": 0,
        "blocking_issues": 0,
        "warnings": 0,
        "completeness_percent": 90.0,
        "issues_total": 1,
        "issues_by_severity": dict.fromkeys(Severity, 0),
        "issues_by_category": dict.fromkeys(RuleCategory, 0),
        "entities": [],
        "rules": [],
        "duration_ms": 1,
    }
    return RunMetrics.model_validate(numbers | values).model_dump(mode="json")


def readiness(score: float | None) -> dict[str, Any]:
    result = ReadinessResult(
        status=ReadinessStatus.REQUIRES_REMEDIATION,
        score=score,
        formula_de="",
        components=[
            ScoreComponent(
                key=key,
                label_de="",
                weight=0.2,
                value=score,
                contribution=0,
                affected=0,
                checked=6,
                explanation_de="",
            )
            for key in ComponentKey
        ],
        reasons=[],
        missing_entities=[],
        open_blocking_issues=0,
    )
    return result.model_dump(mode="json")


def make_run(
    db: Session,
    snapshot: DatasetSnapshot,
    *,
    status: RunStatus = RunStatus.COMPLETED,
    score: float | None = 80.0,
    **metric_values: Any,
) -> AssessmentRun:
    """Runs get increasing timestamps in the order they are created."""
    profile = make_profile(db)
    finished = utcnow() - timedelta(days=1) + timedelta(seconds=next(_counter))
    done = status is RunStatus.COMPLETED
    run = AssessmentRun(
        dataset_id=snapshot.dataset_id,
        snapshot_id=snapshot.id,
        profile_id=profile.id,
        profile_code=profile.code,
        profile_configuration=profile.configuration,
        as_of_date=date(2026, 1, 1),
        status=status,
        created_at=finished,
        started_at=finished,
        finished_at=finished if done else None,
        requested_by=None,
        metrics=metrics(**metric_values) if done else None,
        readiness=readiness(score) if done else None,
        score=score if done else None,
        readiness_status=ReadinessStatus.REQUIRES_REMEDIATION if done else None,
    )
    db.add(run)
    db.commit()
    return run


def make_issue(
    db: Session,
    run: AssessmentRun,
    *,
    rule_code: str = "DQ-016",
    severity: Severity = Severity.MEDIUM,
    category: RuleCategory = RuleCategory.COMPLETENESS,
    status: IssueStatus = IssueStatus.OPEN,
    entity_type: EntityType = BP,
    entity_id: str = "BP-1",
    field: str | None = "postal_code",
    description: str = "Die Postleitzahl hat nicht fünf Ziffern.",
    **values: Any,
) -> QualityIssue:
    version = seed_rule(db, rule_code, severity, category)
    parts = f"{rule_code}|{entity_type}|{entity_id}|{field}"
    issue = QualityIssue(
        run_id=run.id,
        dataset_id=run.dataset_id,
        snapshot_id=run.snapshot_id,
        rule_version_id=version.id,
        rule_code=rule_code,
        category=category,
        entity_type=entity_type,
        entity_id=entity_id,
        field=field,
        severity=severity,
        blocking=values.pop("blocking", severity is Severity.CRITICAL),
        status=status,
        description=description,
        evidence={"reason": "format"},
        proposed_action="Postleitzahl prüfen.",
        fingerprint=hashlib.sha256(parts.encode()).hexdigest(),
        **values,
    )
    db.add(issue)
    db.commit()
    return issue


def make_proposal(
    db: Session, issue: QualityIssue, proposer: User, *, new_value: str | None = "20457", **values: Any
) -> CorrectionProposal:
    proposal = CorrectionProposal(
        issue_id=issue.id,
        dataset_id=issue.dataset_id,
        snapshot_id=issue.snapshot_id,
        entity_type=issue.entity_type,
        entity_id=issue.entity_id,
        field=values.pop("field", "postal_code"),
        old_value=values.pop("old_value", "2045"),
        new_value=new_value,
        reason="Laut Melderegister",
        proposed_by=proposer.id,
        **values,
    )
    db.add(proposal)
    db.commit()
    return proposal


def make_duplicate(
    db: Session,
    run: AssessmentRun,
    key_a: str = "BP-1",
    key_b: str = "BP-2",
    score: float = 93.5,
    **values: Any,
) -> DuplicateCandidate:
    candidate = DuplicateCandidate(
        run_id=run.id,
        dataset_id=run.dataset_id,
        snapshot_id=run.snapshot_id,
        entity_type=values.pop("entity_type", BP),
        key_a=key_a,
        key_b=key_b,
        score=score,
        method=MatchMethod.FUZZY,
        components=[
            {
                "field": "name",
                "label_de": "Name",
                "value_a": "Erika Musterfrau",
                "value_b": "Erica Musterfrau",
                "similarity": 93.0,
                "matched": True,
            },
            {
                "field": "city",
                "label_de": "Ort",
                "value_a": "Hamburg",
                "value_b": "Hamburg",
                "similarity": 100.0,
                "matched": True,
            },
            {
                "field": "email",
                "label_de": "E-Mail",
                "value_a": "erika@example.org",
                "value_b": None,
                "similarity": None,
                "matched": False,
            },
        ],
        blocking_keys=["plz"],
        status=values.pop("status", DuplicateStatus.NEW),
        **values,
    )
    db.add(candidate)
    db.commit()
    return candidate


def make_import(db: Session, dataset: Dataset, user: User) -> ImportJob:
    job = ImportJob(
        dataset_id=dataset.id, source=ImportSource.UPLOAD, status=ImportStatus.STAGED, created_by=user.id
    )
    db.add(job)
    db.commit()
    return job


def make_report(db: Session, run: AssessmentRun, user: User, **values: Any) -> Report:
    report = Report(
        dataset_id=run.dataset_id,
        run_id=run.id,
        snapshot_id=run.snapshot_id,
        report_type=ReportType.ISSUES,
        report_format=ReportFormat.CSV,
        filename="befunde.csv",
        media_type="text/csv",
        size_bytes=3,
        sha256="0" * 64,
        created_by=user.id,
        content=b"a;b",
        **values,
    )
    db.add(report)
    db.commit()
    return report
