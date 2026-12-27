import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import (
    DuplicateStatus,
    EntityType,
    IssueStatus,
    MatchMethod,
    ProposalStatus,
    ReadinessStatus,
    RuleCategory,
    RunStatus,
    Severity,
)
from app.models.base import Base, CreatedAt, UUIDPk, str_enum


class QualityRule(UUIDPk, Base):
    __tablename__ = "quality_rules"

    rule_code: Mapped[str] = mapped_column(String(10), unique=True)
    name_de: Mapped[str] = mapped_column(String(200))
    description_de: Mapped[str] = mapped_column(Text)
    entity_types: Mapped[list[Any]]
    category: Mapped[RuleCategory] = mapped_column(str_enum(RuleCategory))
    remediation_guidance: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(default=True)
    current_version: Mapped[int] = mapped_column(default=1)


class RuleVersion(UUIDPk, CreatedAt, Base):
    """Every change of severity or configuration adds a version; issues point to the one used."""

    __tablename__ = "rule_versions"
    __table_args__ = (UniqueConstraint("rule_id", "version"),)

    rule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quality_rules.id", ondelete="CASCADE"))
    version: Mapped[int]
    severity: Mapped[Severity] = mapped_column(str_enum(Severity))
    configuration: Mapped[dict[str, Any]]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    rule: Mapped[QualityRule] = relationship()


class MigrationProfile(UUIDPk, CreatedAt, Base):
    __tablename__ = "migration_profiles"

    code: Mapped[str] = mapped_column(String(60), unique=True)
    name_de: Mapped[str] = mapped_column(String(160))
    description_de: Mapped[str] = mapped_column(Text)
    # Validated by app.schemas.profiles.ProfileConfig
    configuration: Mapped[dict[str, Any]]
    is_builtin: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime | None]


class AssessmentRun(UUIDPk, CreatedAt, Base):
    __tablename__ = "assessment_runs"

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_snapshots.id", ondelete="CASCADE"), index=True
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("migration_profiles.id"))
    # Copies of what was used, so later configuration changes do not alter history.
    profile_code: Mapped[str] = mapped_column(String(60))
    profile_configuration: Mapped[dict[str, Any]]
    as_of_date: Mapped[date]
    status: Mapped[RunStatus] = mapped_column(str_enum(RunStatus), index=True)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Validated by app.schemas.assessments.RunMetrics / ReadinessResult
    metrics: Mapped[dict[str, Any] | None]
    readiness: Mapped[dict[str, Any] | None]
    score: Mapped[float | None]
    readiness_status: Mapped[ReadinessStatus | None] = mapped_column(str_enum(ReadinessStatus))


class QualityIssue(UUIDPk, CreatedAt, Base):
    __tablename__ = "quality_issues"
    __table_args__ = (
        UniqueConstraint("run_id", "fingerprint"),
        Index("ix_quality_issues_run_rule", "run_id", "rule_code"),
        Index("ix_quality_issues_run_status", "run_id", "status"),
        Index("ix_quality_issues_dataset_fingerprint", "dataset_id", "fingerprint"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assessment_runs.id", ondelete="CASCADE"))
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_snapshots.id", ondelete="CASCADE"), index=True
    )
    rule_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rule_versions.id"))
    rule_code: Mapped[str] = mapped_column(String(10))
    category: Mapped[RuleCategory] = mapped_column(str_enum(RuleCategory))
    entity_type: Mapped[EntityType] = mapped_column(str_enum(EntityType))
    entity_id: Mapped[str] = mapped_column(String(40))  # business key within the snapshot
    field: Mapped[str | None] = mapped_column(String(60))
    severity: Mapped[Severity] = mapped_column(str_enum(Severity))
    blocking: Mapped[bool]
    status: Mapped[IssueStatus] = mapped_column(str_enum(IssueStatus), default=IssueStatus.OPEN)
    description: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]]
    proposed_action: Mapped[str] = mapped_column(Text)
    # Stable across runs of the same data set; used to show earlier decisions, never to apply them.
    fingerprint: Mapped[str] = mapped_column(String(64))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    reviewed_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]

    rule_version: Mapped[RuleVersion] = relationship()


class IssueComment(UUIDPk, CreatedAt, Base):
    __tablename__ = "issue_comments"

    issue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quality_issues.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)


class DuplicateCandidate(UUIDPk, CreatedAt, Base):
    __tablename__ = "duplicate_candidates"
    __table_args__ = (
        UniqueConstraint("run_id", "entity_type", "key_a", "key_b"),
        # Byte order as in Python; the default collation of the database may sort differently.
        CheckConstraint('key_a COLLATE "C" < key_b COLLATE "C"', name="ordered_pair"),
        Index("ix_duplicate_candidates_run_status", "run_id", "status"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assessment_runs.id", ondelete="CASCADE"))
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_snapshots.id", ondelete="CASCADE"))
    entity_type: Mapped[EntityType] = mapped_column(str_enum(EntityType))
    key_a: Mapped[str] = mapped_column(String(40))
    key_b: Mapped[str] = mapped_column(String(40))
    score: Mapped[float]  # similarity 0-100, NOT a probability
    method: Mapped[MatchMethod] = mapped_column(str_enum(MatchMethod))
    components: Mapped[list[Any]]  # [{field, label_de, value_a, value_b, similarity, matched}]
    blocking_keys: Mapped[list[Any]]
    status: Mapped[DuplicateStatus] = mapped_column(str_enum(DuplicateStatus), default=DuplicateStatus.NEW)
    reviewed_at: Mapped[datetime | None]


class CorrectionProposal(UUIDPk, CreatedAt, Base):
    __tablename__ = "correction_proposals"

    # Empty when somebody changes a record without a finding.
    issue_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("quality_issues.id", ondelete="CASCADE"), index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_snapshots.id", ondelete="CASCADE"))
    entity_type: Mapped[EntityType] = mapped_column(str_enum(EntityType))
    entity_id: Mapped[str] = mapped_column(String(40))
    field: Mapped[str] = mapped_column(String(60))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[ProposalStatus] = mapped_column(str_enum(ProposalStatus), default=ProposalStatus.PROPOSED)
    proposed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    applied_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL")
    )


class ReviewDecision(UUIDPk, CreatedAt, Base):
    """Append-only log of human decisions on issues, duplicates and proposals."""

    __tablename__ = "review_decisions"
    __table_args__ = (Index("ix_review_decisions_subject", "subject_type", "subject_id"),)

    subject_type: Mapped[str] = mapped_column(String(30))  # issue | duplicate | proposal
    subject_id: Mapped[uuid.UUID]
    from_status: Mapped[str] = mapped_column(String(40))
    to_status: Mapped[str] = mapped_column(String(40))
    comment: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
