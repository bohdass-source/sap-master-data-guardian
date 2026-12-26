"""The rules engine against the independently derived manifest of injected defects.

The generator never imports the rules, so agreement means that two separate readings of the rule
semantics match. Equality is required in both directions: nothing missed, nothing invented.
"""

from collections import Counter
from typing import Any

import pytest
from app.demo.generator import DEFAULT_SEED, REFERENCE_DATE, generate_clean, generate_corrupted
from app.domain.dataset_view import DatasetView
from app.duplicate_detection.engine import DuplicateOptions, find_duplicates
from app.migration.builtin_profiles import BUILTIN_PROFILES
from app.quality.engine import run_rules
from app.quality.registry import RULES
from app.quality.types import ActiveRule

PROFILE = next(p.configuration for p in BUILTIN_PROFILES if p.code == "selected_master_data_transfer")


def analyse(records: dict[Any, Any]) -> tuple[Counter[tuple[str, ...]], set[tuple[str, str, str]], list[str]]:
    view = DatasetView(records)
    duplicates = find_duplicates(view, DuplicateOptions())
    rules = [ActiveRule(d, d.severity, d.default_config) for d in RULES.values() if d.enabled_by_default]
    findings = Counter(
        (result.rule.definition.code, f.entity_type.value, f.entity_id, f.field or "")
        for result in run_rules(view, rules, PROFILE, REFERENCE_DATE, duplicates.pairs)
        for f in result.findings
    )
    pairs = {(p.entity_type.value, p.key_a, p.key_b) for p in duplicates.pairs}
    return findings, pairs, list(duplicates.notes)


@pytest.mark.parametrize("seed", [DEFAULT_SEED, 1, 4711])
def test_clean_data_has_no_findings(seed: int) -> None:
    findings, pairs, notes = analyse(generate_clean(seed))
    assert not findings
    assert not pairs
    assert not notes


@pytest.mark.parametrize("seed", [DEFAULT_SEED, 1, 4711])
def test_corrupted_data_yields_exactly_the_expected_findings(seed: int) -> None:
    records, manifest = generate_corrupted(seed)
    findings, pairs, _ = analyse(records)
    expected = Counter(
        (e["rule_code"], e["entity_type"], e["entity_id"], e["field"] or "")
        for e in manifest["expected_findings"]
    )
    assert not expected - findings, "injected defects that the rules missed"
    assert not findings - expected, "findings nobody injected"
    assert pairs == {(p["entity_type"], p["key_a"], p["key_b"]) for p in manifest["expected_duplicate_pairs"]}


def test_every_default_rule_is_exercised() -> None:
    _, manifest = generate_corrupted(DEFAULT_SEED)
    covered = {e["rule_code"] for e in manifest["expected_findings"]}
    # DQ-021 needs a freshness limit, which the default profile does not set.
    assert covered == {c for c, d in RULES.items() if d.enabled_by_default} - {"DQ-021"}
