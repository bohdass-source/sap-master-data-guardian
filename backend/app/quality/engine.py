"""Runs the enabled rules over one snapshot. Pure: no database, no clock, same input same output."""

from collections.abc import Sequence
from datetime import date

from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType
from app.quality.registry import examined_entity_types, validate_config
from app.quality.types import ActiveRule, DuplicatePair, Finding, RuleContext, RuleResult
from app.schemas.profiles import ProfileConfig

_ENTITY_ORDER = {entity_type: i for i, entity_type in enumerate(EntityType)}


class RuleConfigurationError(Exception):
    """A stored configuration does not fit the rule. The message is German and safe to show."""


def run_rules(
    view: DatasetView,
    rules: Sequence[ActiveRule],
    profile: ProfileConfig,
    as_of: date,
    duplicates: Sequence[DuplicatePair],
) -> list[RuleResult]:
    """`rules` holds enabled rules only. Results are ordered by rule code, findings by record."""
    results = []
    for rule in sorted(rules, key=lambda r: r.definition.code):
        code = rule.definition.code
        try:
            configuration = validate_config(code, rule.config)
        except ValueError as exc:
            raise RuleConfigurationError(f"Die Konfiguration der Regel {code} ist ungültig: {exc}") from exc
        active = ActiveRule(rule.definition, rule.severity, configuration)
        context = RuleContext(view, configuration, profile, as_of, tuple(duplicates))
        findings = sorted(rule.definition.check(context), key=_order)
        _require_unique(code, findings)
        checked = sum(view.count(et) for et in examined_entity_types(active, profile))
        results.append(RuleResult(active, checked, tuple(findings)))
    return results


def _order(finding: Finding) -> tuple[int, str, str, str]:
    return (
        _ENTITY_ORDER[finding.entity_type],
        finding.entity_id,
        finding.field or "",
        finding.discriminator,
    )


def _require_unique(code: str, findings: Sequence[Finding]) -> None:
    """Two findings with one fingerprint would be indistinguishable in the review history."""
    seen: set[str] = set()
    for finding in findings:
        fingerprint = finding.fingerprint(code)
        if fingerprint in seen:
            raise RuntimeError(
                f"rule {code} reported {finding.entity_type.value}/{finding.entity_id} "
                f"field={finding.field} twice without a discriminator"
            )
        seen.add(fingerprint)
