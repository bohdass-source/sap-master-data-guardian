import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.domain.enums import EntityType, ReadinessStatus, RuleCategory, RunStatus, Severity
from app.schemas.common import ApiModel, OutModel, UserRef


class EntityMetrics(BaseModel):
    """Per entity group. valid + invalid = total. Duplicate candidates alone do not make a record invalid."""

    entity_type: EntityType
    total_records: int
    valid_records: int
    invalid_records: int
    duplicate_candidates: int = Field(description="records that occur in at least one candidate pair")
    reference_violations: int
    blocking_issues: int
    warnings: int
    completeness_percent: float | None = Field(description="null when no required fields are defined")


class RuleMetrics(BaseModel):
    rule_code: str
    name_de: str
    category: RuleCategory
    severity: Severity
    checked_records: int
    findings: int
    affected_records: int


class RunMetrics(BaseModel):
    total_records: int
    valid_records: int
    invalid_records: int
    duplicate_candidates: int
    reference_violations: int
    blocking_issues: int
    warnings: int
    completeness_percent: float | None
    issues_total: int
    issues_by_severity: dict[Severity, int]
    issues_by_category: dict[RuleCategory, int]
    entities: list[EntityMetrics]
    rules: list[RuleMetrics]
    notes: list[str] = Field(default_factory=list, description="e.g. skipped oversized matching blocks")
    duration_ms: int


class ScoreComponent(BaseModel):
    key: str
    label_de: str
    weight: float = Field(description="normalised share, all weights sum to 1")
    value: float | None = Field(description="0-100; null when nothing was checked")
    contribution: float
    affected: int
    checked: int
    explanation_de: str


class ReadinessReason(BaseModel):
    code: str
    blocking: bool
    message_de: str


class ReadinessResult(BaseModel):
    status: ReadinessStatus
    score: float | None
    formula_de: str = Field(description="the calculation with the actual numbers filled in")
    components: list[ScoreComponent]
    reasons: list[ReadinessReason]
    missing_entities: list[EntityType]
    open_blocking_issues: int


class AssessmentCreate(ApiModel):
    snapshot_id: uuid.UUID
    profile_id: uuid.UUID
    as_of_date: date | None = Field(default=None, description="reference date, default today (Europe/Berlin)")


class AssessmentOut(OutModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    snapshot_id: uuid.UUID
    snapshot_version: int
    profile_id: uuid.UUID
    profile_code: str
    profile_name: str
    as_of_date: date
    status: RunStatus
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    requested_by: UserRef | None
    score: float | None
    readiness_status: ReadinessStatus
    issues_total: int | None
    blocking_issues: int | None


class AssessmentDetail(AssessmentOut):
    metrics: RunMetrics | None
    readiness: ReadinessResult | None = Field(description="as stored when the run finished")


class ReviewProgress(BaseModel):
    issues_total: int
    issues_open: int = Field(description="open or in review")
    issues_decided: int
    duplicates_total: int
    duplicates_open: int


class ReadinessOverview(BaseModel):
    """GET /migration/readiness"""

    assessment: AssessmentOut | None
    metrics: RunMetrics | None
    at_assessment: ReadinessResult | None
    after_review: ReadinessResult | None = Field(
        description="recalculated with today's review decisions; history is not changed"
    )
    review: ReviewProgress | None
    status: ReadinessStatus
    disclaimer_de: str


class TrendPoint(BaseModel):
    run_id: uuid.UUID
    snapshot_id: uuid.UUID
    snapshot_version: int
    finished_at: datetime
    score: float | None
    issues_total: int
    blocking_issues: int
    completeness_percent: float | None


class DashboardOut(BaseModel):
    """GET /dashboard?dataset_id= : everything derived from the latest completed run."""

    dataset_id: uuid.UUID | None
    assessment: AssessmentOut | None
    metrics: RunMetrics | None
    readiness: ReadinessResult | None
    review: ReviewProgress | None
    critical_issues: int | None
    trend: list[TrendPoint]
