"""Metrics, score and readiness status. Pure functions, no database.

Component value = 100 * (1 - affected / checked). `checked` is the number of records of all entity
types examined by the enabled rules of the category, `affected` the number of distinct records with
at least one counted finding. Completeness counts required fields instead of records.

Score = sum(weight * value) / sum(weight) over the components that have a value. The status does not
follow from the score: one open blocking finding is enough for "requires remediation".

What counts after a review:
- false positive: ignored everywhere
- waived: counts in the score, but does not block
- everything else, including rejected and resolved: counts and blocks. A correction is only proven
  by a new assessment of the corrected snapshot.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.catalog import CATALOG
from app.domain.dataset_view import DatasetView, is_blank
from app.domain.enums import (
    EntityType,
    IssueStatus,
    ReadinessStatus,
    RuleCategory,
    Severity,
)
from app.quality.registry import examined_entity_types
from app.quality.types import ActiveRule, DuplicatePair, RuleResult
from app.schemas.assessments import (
    EntityMetrics,
    ReadinessReason,
    ReadinessResult,
    RuleMetrics,
    RunMetrics,
    ScoreComponent,
)
from app.schemas.profiles import ProfileConfig

DUPLICATE_RULE = "DQ-002"
C = RuleCategory

type RecordId = tuple[EntityType, str]
type Slot = tuple[EntityType, str, str]


class ComponentKey(StrEnum):
    COMPLETENESS = "completeness"
    VALIDITY = "validity"
    REFERENTIAL_INTEGRITY = "referential_integrity"
    UNIQUENESS = "uniqueness"
    OTHER = "other"


_LABELS = {
    ComponentKey.COMPLETENESS: "Vollständigkeit",
    ComponentKey.VALIDITY: "Gültigkeit",
    ComponentKey.REFERENTIAL_INTEGRITY: "Referenzielle Integrität",
    ComponentKey.UNIQUENESS: "Eindeutigkeit",
    ComponentKey.OTHER: "Konsistenz, Aktualität und Profilvorgaben",
}
# Completeness is measured by required fields, not by the findings of its category.
_CATEGORIES: dict[ComponentKey, frozenset[RuleCategory]] = {
    ComponentKey.VALIDITY: frozenset({C.VALIDITY}),
    ComponentKey.REFERENTIAL_INTEGRITY: frozenset({C.REFERENTIAL_INTEGRITY}),
    ComponentKey.UNIQUENESS: frozenset({C.UNIQUENESS}),
    ComponentKey.OTHER: frozenset({C.CONSISTENCY, C.TIMELINESS, C.MIGRATION_READINESS}),
}


@dataclass(frozen=True, slots=True)
class IssueState:
    """A finding with its current review state."""

    rule_code: str
    category: RuleCategory
    entity_type: EntityType
    entity_id: str
    blocking: bool
    field: str | None = None
    status: IssueStatus = IssueStatus.OPEN
    blank: bool = False  # the finding says that `field` is empty
    other_record: str | None = None  # second record of a possible duplicate

    @property
    def records(self) -> tuple[RecordId, ...]:
        """Both records of a possible duplicate are affected, although one finding is reported."""
        ids = [self.entity_id] if self.other_record is None else [self.entity_id, self.other_record]
        return tuple((self.entity_type, key) for key in ids)

    @property
    def counted(self) -> bool:
        return self.status is not IssueStatus.FALSE_POSITIVE

    @property
    def enforced(self) -> bool:
        """Relevant for blocking conditions."""
        return self.counted and self.status is not IssueStatus.WAIVED


@dataclass(frozen=True, slots=True)
class ScoreBasis:
    """What was checked when the run was made. Review decisions do not change it."""

    checked: Mapping[ComponentKey, int]  # completeness: required field slots
    empty_required_fields: int


def is_blocking(rule_code: str, severity: Severity, profile: ProfileConfig) -> bool:
    if rule_code in profile.warning_rules:
        return False
    return rule_code in profile.blocking_rules or severity in profile.blocking_severities


def issue_states(results: Iterable[RuleResult], profile: ProfileConfig) -> list[IssueState]:
    """All findings of a new run in the state "open"."""
    return [
        IssueState(
            rule_code=result.rule.definition.code,
            category=result.rule.definition.category,
            entity_type=finding.entity_type,
            entity_id=finding.entity_id,
            blocking=is_blocking(result.rule.definition.code, result.rule.severity, profile),
            field=finding.field,
            blank=finding.evidence.get("reason") == "blank",
            other_record=finding.evidence.get("other_record")
            if result.rule.definition.code == DUPLICATE_RULE
            else None,
        )
        for result in results
        for finding in result.findings
    ]


def _empty_fields(view: DatasetView, profile: ProfileConfig) -> dict[EntityType, tuple[int, int]]:
    """Entity type -> (empty required fields, required fields) summed over all records."""
    return {
        entity_type: (
            sum(is_blank(r.get(f)) for r in view.all(entity_type) for f in set(fields)),
            view.count(entity_type) * len(set(fields)),
        )
        for entity_type, fields in profile.required_fields.items()
        if fields
    }


def build_basis(view: DatasetView, rules: Sequence[ActiveRule], profile: ProfileConfig) -> ScoreBasis:
    examined: dict[ComponentKey, set[EntityType]] = defaultdict(set)
    for rule in rules:
        for key, categories in _CATEGORIES.items():
            if rule.definition.category in categories:
                examined[key].update(examined_entity_types(rule, profile))
    checked = {key: sum(view.count(et) for et in examined[key]) for key in _CATEGORIES}
    slots = _empty_fields(view, profile).values()
    checked[ComponentKey.COMPLETENESS] = sum(total for _, total in slots)
    return ScoreBasis(checked, sum(empty for empty, _ in slots))


def basis_of(stored: ReadinessResult) -> ScoreBasis:
    """The basis of an earlier run, read from its stored result."""
    components = {ComponentKey(c.key): c for c in stored.components}
    return ScoreBasis(
        {key: c.checked for key, c in components.items()}, components[ComponentKey.COMPLETENESS].affected
    )


def build_metrics(
    view: DatasetView,
    results: Sequence[RuleResult],
    profile: ProfileConfig,
    duplicates: Sequence[DuplicatePair],
    *,
    notes: Sequence[str] = (),
    duration_ms: int = 0,
) -> RunMetrics:
    states = issue_states(results, profile)
    invalid = {(s.entity_type, s.entity_id) for s in states if s.rule_code != DUPLICATE_RULE}
    in_pairs = {(p.entity_type, key) for p in duplicates for key in (p.key_a, p.key_b)}
    by_entity: dict[EntityType, list[IssueState]] = defaultdict(list)
    for state in states:
        by_entity[state.entity_type].append(state)
    empty = _empty_fields(view, profile)

    entities = []
    for entity_type in EntityType:
        own = by_entity[entity_type]
        total = view.count(entity_type)
        invalid_count = sum(1 for et, _ in invalid if et is entity_type)
        blocking = sum(s.blocking for s in own)
        entities.append(
            EntityMetrics(
                entity_type=entity_type,
                total_records=total,
                valid_records=total - invalid_count,
                invalid_records=invalid_count,
                duplicate_candidates=sum(1 for et, _ in in_pairs if et is entity_type),
                reference_violations=sum(s.category is C.REFERENTIAL_INTEGRITY for s in own),
                blocking_issues=blocking,
                warnings=len(own) - blocking,
                completeness_percent=_filled_percent(*empty.get(entity_type, (0, 0))),
            )
        )

    severities = Counter(r.rule.severity for r in results for _ in r.findings)
    categories = Counter(s.category for s in states)
    return RunMetrics(
        total_records=view.total,
        valid_records=view.total - len(invalid),
        invalid_records=len(invalid),
        duplicate_candidates=len(in_pairs),
        reference_violations=sum(e.reference_violations for e in entities),
        blocking_issues=sum(e.blocking_issues for e in entities),
        warnings=sum(e.warnings for e in entities),
        completeness_percent=_filled_percent(
            sum(e for e, _ in empty.values()), sum(t for _, t in empty.values())
        ),
        issues_total=len(states),
        issues_by_severity={severity: severities[severity] for severity in Severity},
        issues_by_category={category: categories[category] for category in RuleCategory},
        entities=entities,
        rules=[
            RuleMetrics(
                rule_code=r.rule.definition.code,
                name_de=r.rule.definition.name_de,
                category=r.rule.definition.category,
                severity=r.rule.severity,
                checked_records=r.checked_records,
                findings=len(r.findings),
                affected_records=len({(f.entity_type, f.entity_id) for f in r.findings}),
            )
            for r in results
        ],
        notes=list(notes),
        duration_ms=duration_ms,
    )


def _filled_percent(empty: int, total: int) -> float | None:
    return round(100 * (1 - empty / total), 2) if total else None


def compute_readiness(
    profile: ProfileConfig, metrics: RunMetrics, basis: ScoreBasis, issues: Sequence[IssueState]
) -> ReadinessResult:
    counted = [i for i in issues if i.counted]
    components = _components(profile, basis, issues, counted)
    score = _score(profile, components)
    missing = [
        e.entity_type
        for e in metrics.entities
        if e.total_records == 0 and e.entity_type in profile.required_entities
    ]
    open_blocking = [i for i in counted if i.blocking and i.enforced]
    reasons = [
        *_missing_reasons(metrics, missing),
        *_finding_reasons(metrics, open_blocking),
        *_threshold_reasons(profile, metrics, counted),
        *_reference_reasons(profile, basis, counted),
        *_score_reasons(profile, score),
    ]
    blocked = bool(reasons)
    reasons += _notices(profile, metrics, counted, open_blocking)
    return ReadinessResult(
        status=ReadinessStatus.REQUIRES_REMEDIATION
        if blocked
        else ReadinessStatus.READY_FOR_TECHNICAL_REVIEW,
        score=score,
        formula_de=_formula(profile, components, score),
        components=components,
        reasons=reasons,
        missing_entities=missing,
        open_blocking_issues=len(open_blocking),
    )


# --- Score ----------------------------------------------------------------------------------------


def _components(
    profile: ProfileConfig, basis: ScoreBasis, issues: Sequence[IssueState], counted: Sequence[IssueState]
) -> list[ScoreComponent]:
    affected = {
        key: len({record for i in counted if i.category in categories for record in i.records})
        for key, categories in _CATEGORIES.items()
    }
    affected[ComponentKey.COMPLETENESS] = basis.empty_required_fields - _dismissed_slots(profile, issues)
    weights = profile.weights.model_dump()
    usable = {key: basis.checked[key] > 0 for key in ComponentKey}
    weight_sum = sum(weights[key] for key in ComponentKey if usable[key])

    result = []
    for key in ComponentKey:
        value = round(100 * (1 - affected[key] / basis.checked[key]), 2) if usable[key] else None
        weight = weights[key] / weight_sum if value is not None and weight_sum else 0.0
        result.append(
            ScoreComponent(
                key=key.value,
                label_de=_LABELS[key],
                weight=round(weight, 6),
                value=value,
                contribution=round(weight * (value or 0), 4),
                affected=affected[key],
                checked=basis.checked[key],
                explanation_de=_explanation(key, affected[key], basis.checked[key]),
            )
        )
    return result


def _dismissed_slots(profile: ProfileConfig, issues: Sequence[IssueState]) -> int:
    """Empty required fields that a reviewer declared correct as they are."""
    by_slot: dict[Slot, list[IssueState]] = defaultdict(list)
    for issue in issues:
        required = profile.required_fields.get(issue.entity_type, ())
        if issue.blank and issue.field is not None and issue.field in required:
            by_slot[issue.entity_type, issue.entity_id, issue.field].append(issue)
    return sum(not any(i.counted for i in group) for group in by_slot.values())


def _used(components: Sequence[ScoreComponent]) -> list[tuple[ComponentKey, float]]:
    return [(ComponentKey(c.key), c.value) for c in components if c.value is not None and c.weight > 0]


def _score(profile: ProfileConfig, components: Sequence[ScoreComponent]) -> float | None:
    """Calculated from the rounded values so that the displayed formula can be checked by hand."""
    weights = profile.weights.model_dump()
    used = _used(components)
    if not used:
        return None
    return round(sum(weights[key] * value for key, value in used) / sum(weights[key] for key, _ in used), 2)


def _formula(profile: ProfileConfig, components: Sequence[ScoreComponent], score: float | None) -> str:
    weights = profile.weights.model_dump()
    used = _used(components)
    if score is None:
        return "Kein Score: Es wurde kein Bestandteil mit einem Gewicht größer als 0 geprüft."
    terms = " + ".join(f"{number_de(weights[key])} × {number_de(value, 2)}" for key, value in used)
    total = number_de(sum(weights[key] for key, _ in used))
    return f"Score = ({terms}) / {total} = {number_de(score, 2)}"


def _explanation(key: ComponentKey, affected: int, checked: int) -> str:
    if checked == 0:
        return "Nicht geprüft. Das Gewicht verteilt sich auf die übrigen Bestandteile."
    if key is ComponentKey.COMPLETENESS:
        return f"{count_de(affected)} von {count_de(checked)} Pflichtangaben des Profils fehlen."
    text = (
        f"{count_de(affected)} von {count_de(checked)} geprüften Datensätzen haben mindestens einen Befund."
    )
    if key is ComponentKey.UNIQUENESS:
        text += " Bei möglichen Dubletten zählen beide Datensätze, solange sie nicht ausgeschlossen sind."
    return text


def number_de(value: float, decimals: int | None = None) -> str:
    """German notation: 1.234,50. Without `decimals` trailing zeros are dropped."""
    text = f"{value:,.4f}" if decimals is None else f"{value:,.{decimals}f}"
    if decimals is None:
        text = text.rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))


def count_de(value: int) -> str:
    return f"{value:,}".replace(",", ".")


# --- Reasons --------------------------------------------------------------------------------------


def _missing_reasons(metrics: RunMetrics, missing: Sequence[EntityType]) -> list[ReadinessReason]:
    reasons = [
        ReadinessReason(
            code="missing_entity",
            blocking=True,
            message_de=f"Die Datengruppe „{CATALOG[et].label_de_plural}“ wird vom Profil verlangt, enthält "
            "aber keine Datensätze.",
        )
        for et in missing
    ]
    if metrics.total_records == 0:
        reasons.append(
            ReadinessReason(
                code="no_records",
                blocking=True,
                message_de="Die Datenversion enthält keine Datensätze, es gibt nichts zu bewerten.",
            )
        )
    return reasons


def _rule_name(metrics: RunMetrics, code: str) -> str:
    name = next((r.name_de for r in metrics.rules if r.rule_code == code), "")
    return f"{code} ({name})" if name else code


def _finding_reasons(metrics: RunMetrics, blocking: Sequence[IssueState]) -> list[ReadinessReason]:
    return [
        ReadinessReason(
            code="blocking_findings",
            blocking=True,
            message_de=f"Regel {_rule_name(metrics, code)}: {_findings_de(count, 'blockierender')} offen.",
        )
        for code, count in sorted(Counter(i.rule_code for i in blocking).items())
    ]


def _findings_de(count: int, adjective: str) -> str:
    return f"1 {adjective} Befund" if count == 1 else f"{count_de(count)} {adjective[:-1]} Befunde"


def _threshold_reasons(
    profile: ProfileConfig, metrics: RunMetrics, counted: Sequence[IssueState]
) -> list[ReadinessReason]:
    reasons = []
    checked = {r.rule_code: r.checked_records for r in metrics.rules}
    for code, threshold in sorted(profile.rule_thresholds.items()):
        if code in profile.warning_rules or code not in checked:
            continue
        findings = [i for i in counted if i.rule_code == code and i.enforced]
        if threshold.max_findings is not None and len(findings) > threshold.max_findings:
            reasons.append(
                ReadinessReason(
                    code="threshold_findings",
                    blocking=True,
                    message_de=f"Regel {_rule_name(metrics, code)}: {count_de(len(findings))} Befunde, "
                    f"erlaubt sind höchstens {count_de(threshold.max_findings)}.",
                )
            )
        percent = 100 * len({r for i in findings for r in i.records}) / checked[code] if checked[code] else 0
        if threshold.max_percent is not None and percent > threshold.max_percent:
            reasons.append(
                ReadinessReason(
                    code="threshold_percent",
                    blocking=True,
                    message_de=f"Regel {_rule_name(metrics, code)}: {number_de(percent, 2)} % der geprüften "
                    f"Datensätze betroffen, erlaubt sind höchstens {number_de(threshold.max_percent)} %.",
                )
            )
    return reasons


def _reference_reasons(
    profile: ProfileConfig, basis: ScoreBasis, counted: Sequence[IssueState]
) -> list[ReadinessReason]:
    limit = profile.max_reference_violation_percent
    checked = basis.checked[ComponentKey.REFERENTIAL_INTEGRITY]
    if limit is None or not checked:
        return []
    affected = {
        record
        for i in counted
        if i.category is C.REFERENTIAL_INTEGRITY and i.enforced and i.rule_code not in profile.warning_rules
        for record in i.records
    }
    percent = 100 * len(affected) / checked
    if percent <= limit:
        return []
    return [
        ReadinessReason(
            code="reference_violations",
            blocking=True,
            message_de=f"{number_de(percent, 2)} % der geprüften Datensätze ({count_de(len(affected))} von "
            f"{count_de(checked)}) haben Referenzfehler, erlaubt sind höchstens {number_de(limit)} %.",
        )
    ]


def _score_reasons(profile: ProfileConfig, score: float | None) -> list[ReadinessReason]:
    minimum = profile.minimum_score
    if score is None:
        message = f"Es konnte kein Score berechnet werden, das Profil verlangt {number_de(minimum)}."
    else:
        message = f"Der Score {number_de(score, 2)} liegt unter dem Mindestwert {number_de(minimum)}."
    if minimum <= 0 or (score is not None and score >= minimum):
        return []
    return [ReadinessReason(code="score_below_minimum", blocking=True, message_de=message)]


def _notices(
    profile: ProfileConfig,
    metrics: RunMetrics,
    counted: Sequence[IssueState],
    open_blocking: Sequence[IssueState],
) -> list[ReadinessReason]:
    """Facts that do not block but belong to an honest picture."""
    messages: list[tuple[str, str]] = []
    waived = sum(i.status is IssueStatus.WAIVED for i in counted)
    warnings = len(counted) - len(open_blocking) - waived
    if warnings:
        messages.append(("warnings", f"{_findings_de(warnings, 'weiterer')} ohne blockierende Wirkung."))
    if waived:
        messages.append(
            (
                "waived_findings",
                f"{_findings_de(waived, 'begründet ausgenommener')}: im Score enthalten, nicht blockierend.",
            )
        )
    active = {r.rule_code for r in metrics.rules}
    expected = {*profile.blocking_rules, *profile.rule_thresholds}
    messages += [
        (
            "rule_not_run",
            f"Regel {code} ist im Profil vorgesehen, war aber deaktiviert und wurde nicht geprüft.",
        )
        for code in sorted(expected - active)
    ]
    return [ReadinessReason(code=code, blocking=False, message_de=text) for code, text in messages]
