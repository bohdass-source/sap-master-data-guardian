import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import AIProvider
from app.schemas.common import ApiModel


class Fact(BaseModel):
    """A verified statement from the database that a generated text may cite."""

    id: str = Field(description="F1, F2, ...")
    label: str
    value: str
    source: str = Field(description="e.g. Regel DQ-003 v1, Vertragskonto 2000000123")


class IssueExplanation(BaseModel):
    """Structured output every provider must return. Validated before it is shown."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1200)
    migration_impact: str = Field(min_length=1, max_length=1500)
    dependencies: list[str] = Field(max_length=10)
    recommended_steps: list[str] = Field(min_length=1, max_length=10)
    cited_facts: list[str] = Field(min_length=1, max_length=30, description="ids of the facts used")
    limitations: str = Field(max_length=800)


class AssessmentSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=2000)
    key_findings: list[str] = Field(min_length=1, max_length=10)
    next_steps: list[str] = Field(min_length=1, max_length=10)
    cited_facts: list[str] = Field(min_length=1, max_length=40)


class TicketDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=10)
    cited_facts: list[str] = Field(min_length=1, max_length=30)


class ExplainIssueRequest(ApiModel):
    issue_id: uuid.UUID
    question: str | None = Field(default=None, max_length=500)


class TicketDraftRequest(ApiModel):
    issue_id: uuid.UUID


class SummarizeRequest(ApiModel):
    run_id: uuid.UUID


class GenerationMeta(BaseModel):
    generation_id: uuid.UUID
    provider: AIProvider
    provider_label: str = Field(description="'Regelbasierte Vorlage (kein KI-Modell)' for offline")
    is_language_model: bool
    model: str
    fallback_reason: str | None
    masked_fields: list[str]
    question_answered: bool = Field(description="false: offline templates cannot answer free questions")
    created_at: datetime


class ExplainIssueResponse(BaseModel):
    result: IssueExplanation
    facts: list[Fact]
    meta: GenerationMeta


class SummarizeResponse(BaseModel):
    result: AssessmentSummary
    facts: list[Fact]
    meta: GenerationMeta


class TicketDraftResponse(BaseModel):
    result: TicketDraft
    facts: list[Fact]
    meta: GenerationMeta


class PriorityItem(BaseModel):
    rank: int
    rule_code: str
    rule_name: str
    findings: int
    blocking: int
    dependent_records: int = Field(description="records that hang below the affected ones")
    priority_score: float
    reason_de: str


class PrioritiesOut(BaseModel):
    """Deterministic ranking, no language model involved."""

    run_id: uuid.UUID
    method_de: str
    items: list[PriorityItem]


class AIStatus(BaseModel):
    configured_provider: AIProvider
    active_provider: AIProvider
    provider_label: str
    model: str
    external_data_transfer: bool
    status: Literal["ready", "unavailable", "blocked_by_configuration"]
    message_de: str
