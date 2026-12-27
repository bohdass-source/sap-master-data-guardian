"""Rules engine and registry, independent of single rules."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from typing import Any

import pytest
from app.domain.catalog import CATALOG
from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType as E
from app.quality.engine import RuleConfigurationError, run_rules
from app.quality.registry import RULES, examined_entity_types, validate_config
from app.quality.types import ActiveRule, Finding, RuleContext
from app.schemas.profiles import ProfileConfig

AS_OF = date(2026, 1, 1)
PROFILE = ProfileConfig()
VIEW = DatasetView({E.CONTRACT_ACCOUNT: [{"account_number": k, "partner_number": None} for k in ("B", "A")]})


def rule(code: str, **changes: Any) -> ActiveRule:
    definition = replace(RULES[code], **changes)
    return ActiveRule(definition, definition.severity, {})


def test_registry_holds_exactly_the_rules_of_the_contract() -> None:
    assert list(RULES) == [f"DQ-{n:03d}" for n in range(1, 22)]


@pytest.mark.parametrize("definition", RULES.values(), ids=list(RULES))
def test_every_rule_is_described_and_has_a_valid_default(definition: Any) -> None:
    assert definition.name_de
    assert len(definition.description_de) > 40
    assert len(definition.remediation_guidance) > 20
    assert definition.entity_types
    assert validate_config(definition.code, definition.default_config) == definition.default_config
    assert validate_config(definition.code, {}) == definition.default_config


def test_results_are_ordered_and_do_not_depend_on_input_order() -> None:
    results = run_rules(VIEW, [rule("DQ-019"), rule("DQ-003")], PROFILE, AS_OF, [])
    assert [r.rule.definition.code for r in results] == ["DQ-003", "DQ-019"]
    assert [f.entity_id for f in results[0].findings] == ["A", "B"]


def test_only_the_given_rules_run() -> None:
    assert run_rules(VIEW, [], PROFILE, AS_OF, []) == []


def test_checked_records_count_the_examined_groups() -> None:
    [result] = run_rules(VIEW, [rule("DQ-003")], PROFILE, AS_OF, [])
    assert result.checked_records == 2


def test_two_findings_with_one_fingerprint_are_refused() -> None:
    def twice(_: RuleContext) -> Iterator[Finding]:
        yield Finding(E.CONTRACT, "C1", "a", {})
        yield Finding(E.CONTRACT, "C1", "b", {})

    with pytest.raises(RuntimeError, match="DQ-003"):
        run_rules(VIEW, [rule("DQ-003", check=twice)], PROFILE, AS_OF, [])


def test_discriminator_separates_findings() -> None:
    def twice(_: RuleContext) -> Iterator[Finding]:
        yield Finding(E.CONTRACT, "C1", "a", {}, discriminator="2")
        yield Finding(E.CONTRACT, "C1", "b", {}, discriminator="1")

    [result] = run_rules(VIEW, [rule("DQ-003", check=twice)], PROFILE, AS_OF, [])
    assert [f.discriminator for f in result.findings] == ["1", "2"]


def test_invalid_stored_configuration_names_the_rule() -> None:
    broken = ActiveRule(RULES["DQ-013"], RULES["DQ-013"].severity, {"scope": "planet"})
    with pytest.raises(RuleConfigurationError, match="DQ-013"):
        run_rules(VIEW, [broken], PROFILE, AS_OF, [])


@pytest.mark.parametrize(
    ("code", "configuration", "message"),
    [
        ("DQ-099", {}, "Unbekannte Regel"),
        ("DQ-003", {"anything": 1}, "anything: unbekannter Schlüssel"),
        ("DQ-001", {"required_person": ["nickname"]}, "unbekannte Felder: nickname"),
        ("DQ-001", {"required_person": "last_name"}, "erwartet wird eine Liste"),
        ("DQ-002", {"min_score": 101}, "höchstens 100"),
        ("DQ-002", {"max_block_size": 1}, "mindestens 2"),
        ("DQ-007", {"allow_same_day_change": "vielleicht"}, "true oder false"),
        ("DQ-013", {"scope": "planet"}, "erlaubt sind 'dataset' oder 'division'"),
        ("DQ-019", {"isolated": ["devices"]}, "nicht unterstützt: devices"),
    ],
)
def test_invalid_configuration_is_rejected_with_a_german_reason(
    code: str, configuration: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        validate_config(code, configuration)


def test_partial_configuration_is_completed_with_defaults() -> None:
    assert validate_config("DQ-011", {"check_location_match": False}) == {
        "check_serial_reuse": True,
        "check_location_match": False,
        "ignore_same_location": True,
    }


def test_examined_groups_follow_profile_and_configuration() -> None:
    age = rule("DQ-021")
    assert examined_entity_types(age, PROFILE) == ()
    with_limit = ProfileConfig(max_record_age_days=1)
    assert E.LOCATION_ASSIGNMENT not in examined_entity_types(age, with_limit)
    assert examined_entity_types(rule("DQ-020"), PROFILE) == ()
    assert set(examined_entity_types(rule("DQ-019"), PROFILE)) == set(RULES["DQ-019"].entity_types)


def test_findings_never_contain_personal_values() -> None:
    """Every personal field holds a marker; no rule may repeat it anywhere."""
    marker = "GEHEIM"
    records: dict[E, list[dict[str, Any]]] = {}
    for entity_type, definition in CATALOG.items():
        row: dict[str, Any] = {f.name: marker if f.pii else None for f in definition.fields}
        records[entity_type] = [row | {definition.key: f"K{i}"} for i in (1, 2)]
    partners = records[E.BUSINESS_PARTNER]
    partners[0]["partner_type"] = "PERSON"
    partners[0]["postal_code"] = "123"
    required = {et: list(d.field_names) for et, d in CATALOG.items()}
    profile = ProfileConfig(required_fields=required, max_record_age_days=1)
    results = run_rules(DatasetView(records), [rule(code) for code in RULES], profile, AS_OF, [])
    found = [f for r in results for f in r.findings]
    assert len(found) > 50
    assert not [f for f in found if marker in f"{f.description}{f.evidence}{f.proposed_action}"]
