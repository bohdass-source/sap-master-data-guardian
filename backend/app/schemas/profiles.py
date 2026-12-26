import uuid
from datetime import datetime
from typing import Any, Self

from pydantic import Field, field_validator, model_validator

from app.domain.catalog import CATALOG
from app.domain.enums import EntityType, RuleCategory, Severity
from app.schemas.common import ApiModel, OutModel


class ScoreWeights(ApiModel):
    """Demonstration weights, not an official SAP method. They are normalised by their sum."""

    completeness: float = Field(default=25, ge=0, le=100)
    validity: float = Field(default=20, ge=0, le=100)
    referential_integrity: float = Field(default=30, ge=0, le=100)
    uniqueness: float = Field(default=15, ge=0, le=100)
    other: float = Field(default=10, ge=0, le=100)

    @model_validator(mode="after")
    def _positive_sum(self) -> Self:
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("at least one weight must be greater than zero")
        return self


class RuleThreshold(ApiModel):
    """More findings than this turn the rule into a blocker for the profile."""

    max_findings: int | None = Field(default=None, ge=0)
    max_percent: float | None = Field(default=None, ge=0, le=100, description="of the checked records")


class ProfileConfig(ApiModel):
    required_entities: list[EntityType] = Field(default_factory=list)
    required_fields: dict[EntityType, list[str]] = Field(default_factory=dict)
    blocking_rules: list[str] = Field(default_factory=list, description="every open finding blocks")
    blocking_severities: list[Severity] = Field(default_factory=list)
    warning_rules: list[str] = Field(default_factory=list, description="never block, whatever the severity")
    rule_thresholds: dict[str, RuleThreshold] = Field(default_factory=dict)
    max_reference_violation_percent: float | None = Field(default=None, ge=0, le=100)
    max_record_age_days: int | None = Field(default=None, ge=1, description="data freshness (DQ-021)")
    minimum_score: float = Field(default=0, ge=0, le=100)
    weights: ScoreWeights = Field(default_factory=ScoreWeights)

    @field_validator("required_fields")
    @classmethod
    def _known_fields(cls, value: dict[EntityType, list[str]]) -> dict[EntityType, list[str]]:
        for entity_type, fields in value.items():
            unknown = set(fields) - set(CATALOG[entity_type].field_names)
            if unknown:
                raise ValueError(f"unknown fields for {entity_type}: {sorted(unknown)}")
        return value


class ProfileOut(OutModel):
    id: uuid.UUID
    code: str
    name_de: str
    description_de: str
    configuration: ProfileConfig
    is_builtin: bool
    updated_at: datetime | None


class ProfileCreate(ApiModel):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{2,59}$")
    name_de: str = Field(min_length=1, max_length=160)
    description_de: str = Field(default="", max_length=4000)
    configuration: ProfileConfig


class ProfileUpdate(ApiModel):
    name_de: str | None = Field(default=None, min_length=1, max_length=160)
    description_de: str | None = Field(default=None, max_length=4000)
    configuration: ProfileConfig | None = None


class RuleOut(OutModel):
    id: uuid.UUID
    rule_code: str
    name_de: str
    description_de: str
    entity_types: list[EntityType]
    category: RuleCategory
    severity: Severity
    enabled: bool
    configuration: dict[str, Any]
    default_configuration: dict[str, Any]
    rule_version: int
    remediation_guidance: str


class RuleUpdate(ApiModel):
    enabled: bool | None = None
    severity: Severity | None = None
    configuration: dict[str, Any] | None = None


class RuleVersionOut(OutModel):
    version: int
    severity: Severity
    configuration: dict[str, Any]
    created_at: datetime
