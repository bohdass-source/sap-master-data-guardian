"""Contracts of the deterministic rules engine."""

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType, MatchMethod, RuleCategory, Severity
from app.schemas.profiles import ProfileConfig


@dataclass(frozen=True, slots=True)
class DuplicatePair:
    """Candidate pair, key_a < key_b. `score` is a similarity, not a probability."""

    entity_type: EntityType
    key_a: str
    key_b: str
    score: float
    method: MatchMethod
    components: tuple[dict[str, Any], ...]  # shape: app.schemas.issues.MatchComponent
    blocking_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Finding:
    """One detected violation. `evidence` holds JSON-serialisable facts only."""

    entity_type: EntityType
    entity_id: str
    description: str  # German
    evidence: dict[str, Any]
    field: str | None = None
    proposed_action: str | None = None  # German; default: guidance of the rule
    # Separates several findings of one rule on the same record and field.
    discriminator: str = ""

    def fingerprint(self, rule_code: str) -> str:
        parts = [rule_code, self.entity_type.value, self.entity_id, self.field or "", self.discriminator]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class RuleContext:
    view: DatasetView
    config: Mapping[str, Any]
    profile: ProfileConfig
    as_of: date
    duplicates: tuple[DuplicatePair, ...] = ()


RuleCheck = Callable[[RuleContext], Iterable[Finding]]


@dataclass(frozen=True, slots=True)
class RuleDefinition:
    code: str
    name_de: str
    description_de: str
    entity_types: tuple[EntityType, ...]
    category: RuleCategory
    severity: Severity
    remediation_guidance: str
    check: RuleCheck
    default_config: Mapping[str, Any] = field(default_factory=dict)
    enabled_by_default: bool = True


@dataclass(frozen=True, slots=True)
class ActiveRule:
    """A definition combined with the stored severity and configuration."""

    definition: RuleDefinition
    severity: Severity
    config: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class RuleResult:
    rule: ActiveRule
    checked_records: int
    findings: tuple[Finding, ...]
