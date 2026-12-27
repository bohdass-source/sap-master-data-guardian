import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.enums import (
    DuplicateStatus,
    EntityType,
    IssueStatus,
    MatchMethod,
    ProposalStatus,
    RuleCategory,
    Severity,
)
from app.schemas.common import ApiModel, OutModel, TimelineEntry, UserRef


class IssueOut(OutModel):
    id: uuid.UUID
    run_id: uuid.UUID
    dataset_id: uuid.UUID
    snapshot_id: uuid.UUID
    snapshot_version: int
    rule_code: str
    rule_name: str
    category: RuleCategory
    entity_type: EntityType
    entity_id: str
    field: str | None
    severity: Severity
    blocking: bool
    status: IssueStatus
    description: str
    proposed_action: str
    assigned_to: UserRef | None
    created_at: datetime
    reviewed_at: datetime | None
    resolved_at: datetime | None


class CommentOut(OutModel):
    id: uuid.UUID
    author: UserRef
    body: str
    created_at: datetime


class DecisionOut(OutModel):
    id: uuid.UUID
    from_status: str
    to_status: str
    comment: str
    decided_by: UserRef
    created_at: datetime


class ProposalOut(OutModel):
    id: uuid.UUID
    issue_id: uuid.UUID | None = Field(description="null for a change of a record without a finding")
    snapshot_id: uuid.UUID
    snapshot_version: int
    entity_type: EntityType
    entity_id: str
    field: str
    old_value: str | None
    new_value: str | None
    reason: str
    status: ProposalStatus
    proposed_by: UserRef
    created_at: datetime
    applied_snapshot_id: uuid.UUID | None
    can_decide: bool = Field(description="caller may reject (four-eyes: not the proposer)")
    can_approve: bool = Field(description="caller may also approve: only for the latest version")
    can_revoke: bool = Field(description="caller may take back an approval that is not applied yet")


class PreviousDecision(BaseModel):
    """Decision on the same finding in an earlier run. Information only, never applied automatically."""

    issue_id: uuid.UUID
    snapshot_version: int
    status: IssueStatus
    reviewed_at: datetime | None


class IssueDetail(IssueOut):
    latest_snapshot_version: int = Field(description="corrections are possible for this version only")
    evidence: dict[str, Any]
    rule_version: int
    rule_configuration: dict[str, Any]
    remediation_guidance: str
    record: dict[str, Any] | None = Field(description="affected record, PII masked")
    comments: list[CommentOut]
    decisions: list[DecisionOut]
    proposals: list[ProposalOut]
    timeline: list[TimelineEntry]
    allowed_transitions: list[IssueStatus]
    assignees: list[UserRef] = Field(description="who can be assigned; empty if the caller may not assign")
    previous_decision: PreviousDecision | None


class IssueTransition(ApiModel):
    status: IssueStatus
    comment: str = Field(default="", max_length=4000)


class IssueAssign(ApiModel):
    user_id: uuid.UUID | None


class CommentCreate(ApiModel):
    body: str = Field(min_length=1, max_length=4000)


class ProposalCreate(ApiModel):
    field: str = Field(max_length=60)
    new_value: str | None = Field(max_length=200, description="null clears the field")
    reason: str = Field(min_length=1, max_length=2000)


class RecordChangeCreate(ProposalCreate):
    """Change of any record of the latest version, without a finding."""

    snapshot_id: uuid.UUID
    entity_type: EntityType
    entity_id: str = Field(min_length=1, max_length=40)


class ProposalDecision(ApiModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=4000)


class ApplyCorrections(ApiModel):
    snapshot_id: uuid.UUID
    label: str = Field(default="", max_length=200)


class ApplyResult(BaseModel):
    snapshot_id: uuid.UUID
    snapshot_version: int
    applied: int


class MatchComponent(BaseModel):
    field: str
    label_de: str
    value_a: str | None
    value_b: str | None
    similarity: float | None = Field(description="0-100; null when a value is missing")
    matched: bool


class DuplicateOut(OutModel):
    id: uuid.UUID
    run_id: uuid.UUID
    dataset_id: uuid.UUID
    entity_type: EntityType
    key_a: str
    key_b: str
    label_a: str
    label_b: str
    score: float = Field(description="similarity 0-100, not a probability")
    method: MatchMethod
    matching_fields: list[str]
    status: DuplicateStatus
    created_at: datetime
    reviewed_at: datetime | None


class DuplicateDetail(DuplicateOut):
    components: list[MatchComponent]
    record_a: dict[str, Any]
    record_b: dict[str, Any]
    blocking_keys: list[str]
    decisions: list[DecisionOut]
    allowed_transitions: list[DuplicateStatus]
    notice_de: str


class DuplicateReview(ApiModel):
    status: DuplicateStatus
    comment: str = Field(default="", max_length=4000)
