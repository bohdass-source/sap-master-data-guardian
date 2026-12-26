"""Score and status. All expected numbers are calculated by hand in the comments."""

from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest
from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType as E
from app.domain.enums import IssueStatus, MatchMethod, ReadinessStatus, RuleCategory, Severity
from app.migration.builtin_profiles import BUILTIN_PROFILES, DEFAULT_PROFILE_CODE
from app.migration.readiness import (
    ComponentKey,
    IssueState,
    ScoreBasis,
    basis_of,
    build_basis,
    build_metrics,
    compute_readiness,
    is_blocking,
    issue_states,
    number_de,
)
from app.quality.engine import run_rules
from app.quality.registry import RULES
from app.quality.types import ActiveRule, DuplicatePair
from app.schemas.assessments import ReadinessResult, RunMetrics
from app.schemas.profiles import ProfileConfig, RuleThreshold, ScoreWeights

AS_OF = date(2026, 1, 1)
S = IssueStatus
READY, REMEDIATE = ReadinessStatus.READY_FOR_TECHNICAL_REVIEW, ReadinessStatus.REQUIRES_REMEDIATION
NO_ENTITIES = DatasetView({})


def metrics_for(view: DatasetView, codes: tuple[str, ...], profile: ProfileConfig) -> RunMetrics:
    return build_metrics(view, run_rules(view, active(*codes), profile, AS_OF, []), profile, [])


def active(*codes: str) -> list[ActiveRule]:
    return [ActiveRule(RULES[c], RULES[c].severity, {}) for c in codes]


def basis(empty: int = 0, **checked: int) -> ScoreBasis:
    return ScoreBasis({key: checked.get(key.value, 0) for key in ComponentKey}, empty)


def issue(key: str = "K1", code: str = "DQ-006", **changes: Any) -> IssueState:
    values: dict[str, Any] = {
        "rule_code": code,
        "category": RULES[code].category,
        "entity_type": E.CONTRACT,
        "entity_id": key,
        "blocking": False,
    }
    return IssueState(**(values | changes))


SOME_RECORDS = DatasetView(
    {
        E.BUSINESS_PARTNER: [{"partner_number": f"BP{i}", "partner_type": "PERSON"} for i in range(4)],
        E.CONTRACT: [{"contract_number": f"K{i}", "valid_from": AS_OF} for i in range(10)],
    }
)


def assess(
    issues: list[IssueState], score_basis: ScoreBasis, profile: ProfileConfig | None = None
) -> ReadinessResult:
    profile = profile or ProfileConfig()
    codes = ("DQ-002", "DQ-004", "DQ-006", "DQ-007")
    return compute_readiness(profile, metrics_for(SOME_RECORDS, codes, profile), score_basis, issues)


def values(result: ReadinessResult) -> Mapping[str, float | None]:
    return {c.key: c.value for c in result.components}


def codes(result: ReadinessResult, *, blocking: bool = True) -> list[str]:
    return [r.code for r in result.reasons if r.blocking is blocking]


# --- score ----------------------------------------------------------------------------------------


def test_weighted_score_by_hand() -> None:
    result = assess(
        [
            issue("K1"),  # validity: 1 of 10 -> 90
            issue("K1", "DQ-004"),  # references: 1 of 20 -> 95
            issue("K1", "DQ-007"),  # other: 1 of 4 -> 75
        ],
        basis(3, completeness=50, validity=10, referential_integrity=20, uniqueness=8, other=4),
    )
    # completeness: 3 of 50 fields empty -> 94
    assert values(result) == {
        "completeness": 94.0,
        "validity": 90.0,
        "referential_integrity": 95.0,
        "uniqueness": 100.0,
        "other": 75.0,
    }
    # (25*94 + 20*90 + 30*95 + 15*100 + 10*75) / 100 = 9250 / 100
    assert result.score == 92.5
    assert result.formula_de == (
        "Score = (25 × 94,00 + 20 × 90,00 + 30 × 95,00 + 15 × 100,00 + 10 × 75,00) / 100 = 92,50"
    )
    assert sum(c.weight for c in result.components) == pytest.approx(1)
    assert sum(c.contribution for c in result.components) == pytest.approx(92.5)


def test_components_without_checked_records_are_left_out() -> None:
    result = assess([issue()], basis(validity=4, referential_integrity=10))
    # (20*75 + 30*100) / 50 = 90
    assert result.score == 90.0
    assert values(result)["uniqueness"] is None
    assert result.formula_de == "Score = (20 × 75,00 + 30 × 100,00) / 50 = 90,00"
    assert "Nicht geprüft" in result.components[0].explanation_de


def test_weights_are_normalised_by_their_sum() -> None:
    weights = ScoreWeights(completeness=0, validity=1, referential_integrity=3, uniqueness=0, other=0)
    result = assess([issue()], basis(validity=2, referential_integrity=5), ProfileConfig(weights=weights))
    assert result.score == 87.5  # (1*50 + 3*100) / 4


def test_several_findings_on_one_record_count_once() -> None:
    result = assess([issue("K1"), issue("K1", field="valid_to"), issue("K2")], basis(validity=10))
    assert values(result)["validity"] == 80.0


def test_possible_duplicate_affects_both_records() -> None:
    pair = issue("BP1", "DQ-002", entity_type=E.BUSINESS_PARTNER, other_record="BP2")
    same_record_again = issue("BP2", "DQ-002", entity_type=E.BUSINESS_PARTNER, other_record="BP3")
    result = assess([pair, same_record_again], basis(uniqueness=4))
    assert values(result)["uniqueness"] == 25.0  # BP1, BP2, BP3 of 4


def test_nothing_checked_means_no_score() -> None:
    result = assess([], basis())
    assert result.score is None
    assert result.formula_de.startswith("Kein Score")


@pytest.mark.parametrize(
    ("value", "decimals", "text"), [(1234.5, 2, "1.234,50"), (0.5, None, "0,5"), (95, None, "95")]
)
def test_german_numbers(value: float, decimals: int | None, text: str) -> None:
    assert number_de(value, decimals) == text


# --- status ---------------------------------------------------------------------------------------


def test_clean_result_is_ready_for_technical_review() -> None:
    result = assess([], basis(validity=10), ProfileConfig(minimum_score=100))
    assert result.status is READY
    assert result.reasons == []


def test_one_blocking_finding_beats_an_excellent_score() -> None:
    result = assess([issue(blocking=True)], basis(validity=10_000))
    assert result.score == 99.99
    assert result.status is REMEDIATE
    assert result.open_blocking_issues == 1
    assert codes(result) == ["blocking_findings"]
    assert "DQ-006 (Vertragslaufzeit): 1 blockierender Befund offen" in result.reasons[0].message_de


def test_poor_score_without_minimum_does_not_change_the_status() -> None:
    result = assess([issue(f"K{i}") for i in range(9)], basis(validity=10))
    assert result.score == 10.0
    assert result.status is READY
    assert codes(result, blocking=False) == ["warnings"]


def test_score_below_minimum() -> None:
    result = assess([issue()], basis(validity=10), ProfileConfig(minimum_score=95))
    assert result.status is REMEDIATE
    assert result.reasons[0].message_de == "Der Score 90,00 liegt unter dem Mindestwert 95."


def test_missing_required_entity() -> None:
    profile = ProfileConfig(required_entities=[E.CONTRACT, E.DEVICE])
    result = assess([], basis(validity=10), profile)
    assert result.missing_entities == [E.DEVICE]
    assert result.status is REMEDIATE
    assert "Geräte / Zähler" in result.reasons[0].message_de


def test_empty_snapshot_is_never_ready() -> None:
    profile = ProfileConfig()
    metrics = metrics_for(NO_ENTITIES, ("DQ-006",), profile)
    result = compute_readiness(profile, metrics, basis(), [])
    assert result.status is REMEDIATE
    assert codes(result) == ["no_records"]


def test_thresholds_turn_a_rule_into_a_blocker_only_when_exceeded() -> None:
    limit = ProfileConfig(rule_thresholds={"DQ-006": RuleThreshold(max_findings=2, max_percent=20)})
    two = [issue("K1"), issue("K2")]
    assert assess(two, basis(validity=10), limit).status is READY  # 2 findings, 20 %
    result = assess([*two, issue("K3")], basis(validity=10), limit)
    assert codes(result) == ["threshold_findings", "threshold_percent"]
    assert "30,00 %" in result.reasons[1].message_de


def test_reference_violation_percent() -> None:
    limit = ProfileConfig(max_reference_violation_percent=1)
    one = [issue("K1", "DQ-004")]
    assert assess(one, basis(referential_integrity=100), limit).status is READY  # exactly 1 %
    result = assess(one, basis(referential_integrity=99), limit)
    assert codes(result) == ["reference_violations"]
    assert "1,01 %" in result.reasons[0].message_de


def test_warning_rules_never_block() -> None:
    profile = ProfileConfig(
        warning_rules=["DQ-004"],
        blocking_rules=["DQ-004"],
        blocking_severities=[Severity.CRITICAL],
        rule_thresholds={"DQ-004": RuleThreshold(max_findings=0)},
        max_reference_violation_percent=0,
    )
    assert not is_blocking("DQ-004", Severity.CRITICAL, profile)
    assert assess([issue("K1", "DQ-004")], basis(referential_integrity=10), profile).status is READY


def test_disabled_rule_required_by_the_profile_is_mentioned() -> None:
    result = assess([], basis(validity=1), ProfileConfig(blocking_rules=["DQ-012"]))
    assert result.status is READY
    assert codes(result, blocking=False) == ["rule_not_run"]
    assert "DQ-012" in result.reasons[0].message_de


# --- after a review -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "score", "blocking"),
    [
        (S.OPEN, 90.0, 1),
        (S.IN_REVIEW, 90.0, 1),
        (S.APPROVED, 90.0, 1),
        (S.REJECTED, 90.0, 1),  # only the correction was rejected, the defect remains
        (S.RESOLVED, 90.0, 1),  # proven only by a new assessment
        (S.WAIVED, 90.0, 0),
        (S.FALSE_POSITIVE, 100.0, 0),
    ],
)
def test_what_a_decision_changes(status: IssueStatus, score: float, blocking: int) -> None:
    result = assess([issue(blocking=True, status=status)], basis(validity=10))
    assert (result.score, result.open_blocking_issues) == (score, blocking)
    assert result.status is (REMEDIATE if blocking else READY)


def test_waived_findings_do_not_exceed_limits_but_are_mentioned() -> None:
    profile = ProfileConfig(
        rule_thresholds={"DQ-004": RuleThreshold(max_findings=0)}, max_reference_violation_percent=0
    )
    waived = issue("K1", "DQ-004", blocking=True, status=S.WAIVED)
    result = assess([waived], basis(referential_integrity=10), profile)
    assert result.status is READY
    assert codes(result, blocking=False) == ["waived_findings"]


def test_false_positive_on_an_empty_field_restores_completeness() -> None:
    profile = ProfileConfig(required_fields={E.CONTRACT: ["division"]})
    blank = issue("K1", "DQ-020", field="division", blank=True)
    score_basis = basis(2, completeness=10)
    assert values(assess([blank], score_basis, profile))["completeness"] == 80.0
    dismissed = issue("K1", "DQ-020", field="division", blank=True, status=S.FALSE_POSITIVE)
    assert values(assess([dismissed], score_basis, profile))["completeness"] == 90.0


def test_basis_can_be_restored_from_the_stored_result() -> None:
    original = basis(3, completeness=50, validity=10, uniqueness=8)
    stored = ReadinessResult.model_validate_json(assess([], original).model_dump_json())
    assert basis_of(stored) == original


# --- metrics --------------------------------------------------------------------------------------


def test_metrics_of_a_small_data_set() -> None:
    partner = {"partner_type": "PERSON", "first_name": "A", "last_name": "B", "city": "Ort"}
    view = DatasetView(
        {
            E.BUSINESS_PARTNER: [
                partner | {"partner_number": "BP1"},
                partner | {"partner_number": "BP2"},
                partner | {"partner_number": "BP3", "first_name": None, "last_name": None, "city": None},
            ],
            E.CONTRACT_ACCOUNT: [
                {"account_number": "CA1", "partner_number": "BP1"},
                {"account_number": "CA2", "partner_number": "NOPE"},
            ],
        }
    )
    profile = ProfileConfig(
        required_fields={E.BUSINESS_PARTNER: ["partner_type", "city"]},
        blocking_severities=[Severity.CRITICAL],
    )
    rules = active("DQ-001", "DQ-002", "DQ-003")
    pairs = [DuplicatePair(E.BUSINESS_PARTNER, "BP1", "BP2", 90.0, MatchMethod.FUZZY, (), ())]
    results = run_rules(view, rules, profile, AS_OF, pairs)
    metrics = build_metrics(view, results, profile, pairs, notes=["Hinweis"], duration_ms=7)

    assert (metrics.total_records, metrics.valid_records, metrics.invalid_records) == (5, 3, 2)
    assert metrics.duplicate_candidates == 2
    assert metrics.reference_violations == 1
    assert (metrics.issues_total, metrics.blocking_issues, metrics.warnings) == (4, 1, 3)
    assert metrics.completeness_percent == 83.33  # 1 of 6 fields empty
    assert metrics.issues_by_severity == {
        Severity.CRITICAL: 1,
        Severity.HIGH: 2,
        Severity.MEDIUM: 1,
        Severity.LOW: 0,
    }
    assert metrics.issues_by_category[RuleCategory.UNIQUENESS] == 1
    assert (metrics.notes, metrics.duration_ms) == (["Hinweis"], 7)

    by_type = {e.entity_type: e for e in metrics.entities}
    assert len(by_type) == len(E)
    partners = by_type[E.BUSINESS_PARTNER]
    assert (partners.valid_records, partners.invalid_records) == (2, 1)  # a possible duplicate is valid
    assert by_type[E.CONTRACT_ACCOUNT].completeness_percent is None
    identity = metrics.rules[0]
    assert (identity.checked_records, identity.findings, identity.affected_records) == (3, 2, 1)

    # completeness 5/6, references 1 of 2, uniqueness 2 of 3 records in pairs
    result = compute_readiness(
        profile, metrics, build_basis(view, rules, profile), issue_states(results, profile)
    )
    assert values(result) == {
        "completeness": 83.33,
        "validity": None,
        "referential_integrity": 50.0,
        "uniqueness": 33.33,
        "other": None,
    }
    assert result.score == 58.33  # (25*83.33 + 30*50 + 15*33.33) / 70 = 4083.2 / 70


def test_basis_counts_each_group_once_per_component() -> None:
    # DQ-004 and DQ-005 both examine contracts.
    result = build_basis(SOME_RECORDS, active("DQ-004", "DQ-005", "DQ-006", "DQ-021"), ProfileConfig())
    assert result.checked[ComponentKey.REFERENTIAL_INTEGRITY] == 10
    assert result.checked[ComponentKey.OTHER] == 0  # DQ-021 examines nothing without a limit


# --- built-in profiles ----------------------------------------------------------------------------


def test_builtin_profiles_match_the_contract() -> None:
    profiles = {p.code: p.configuration for p in BUILTIN_PROFILES}
    assert set(profiles) == {
        "data_quality_assessment",
        "selected_master_data_transfer",
        "transformation_preparation",
        "custom_scope",
    }
    default = profiles[DEFAULT_PROFILE_CODE]
    assert default.required_entities == list(E)
    assert default.blocking_severities == [Severity.CRITICAL]
    assert default.blocking_rules == ["DQ-012", "DQ-013"]
    assert default.warning_rules == ["DQ-002"]
    assert (default.minimum_score, default.max_reference_violation_percent) == (95, 1)
    assert default.max_record_age_days is None
    for profile in profiles.values():
        used = {*profile.blocking_rules, *profile.warning_rules, *profile.rule_thresholds}
        assert used <= set(RULES)
