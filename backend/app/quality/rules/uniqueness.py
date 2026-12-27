"""Uniqueness: DQ-002, DQ-013."""

from collections import defaultdict
from collections.abc import Iterator
from typing import Annotated, Any, Literal

from pydantic import Field

from app.domain.dataset_view import Record
from app.domain.enums import MatchMethod, RuleCategory, Severity
from app.duplicate_detection.engine import DuplicateOptions
from app.quality.identifiers import has_malo_format
from app.quality.intervals import overlapping_groups
from app.quality.rules.common import E, RuleConfig, config, key_list, key_of, rule, title
from app.quality.types import Finding, RuleContext

Percent = Annotated[float, Field(ge=0, le=100)]
_DEFAULTS = DuplicateOptions()

METHOD_LABELS: dict[MatchMethod, str] = {
    MatchMethod.EXACT: "exakte Übereinstimmung",
    MatchMethod.NORMALIZED: "Übereinstimmung nach Normalisierung",
    MatchMethod.FUZZY: "ähnliche Schreibweise",
    MatchMethod.SEMANTIC: "semantische Ähnlichkeit",
}


# --- DQ-002 ---------------------------------------------------------------------------------------


class DuplicateConfig(RuleConfig):
    """Same fields as DuplicateOptions."""

    min_score: Percent = _DEFAULTS.min_score
    name_threshold: Percent = _DEFAULTS.name_threshold
    street_threshold: Percent = _DEFAULTS.street_threshold
    include_connection_objects: bool = _DEFAULTS.include_connection_objects
    min_address_score: Percent = _DEFAULTS.min_address_score
    max_block_size: int = Field(default=_DEFAULTS.max_block_size, ge=2, le=1000)
    max_pairs: int = Field(default=_DEFAULTS.max_pairs, ge=1, le=2_000_000)
    semantic_threshold: Percent = _DEFAULTS.semantic_threshold

    def options(self) -> DuplicateOptions:
        return DuplicateOptions(**self.model_dump())


def check_duplicate_partners(ctx: RuleContext) -> Iterator[Finding]:
    for pair in ctx.duplicates:
        if pair.entity_type is not E.BUSINESS_PARTNER:
            continue  # address pairs are listed as candidates only
        matching = [c for c in pair.components if c["matched"]]
        score = f"{pair.score:.1f}".replace(".", ",")
        yield Finding(
            entity_type=E.BUSINESS_PARTNER,
            entity_id=pair.key_a,
            discriminator=pair.key_b,
            description=f"{title(E.BUSINESS_PARTNER, pair.key_a)}: mögliche Dublette zu "
            f"{pair.key_b} (Ähnlichkeit {score} von 100, {METHOD_LABELS[pair.method]}). "
            f"Übereinstimmende Felder: {', '.join(c['label_de'] for c in matching)}.",
            evidence={
                "other_record": pair.key_b,
                "score": pair.score,
                "method": pair.method.value,
                "matching_fields": [c["field"] for c in matching],
                "similarities": {c["field"]: c["similarity"] for c in pair.components},
            },
        )


# --- DQ-013 ---------------------------------------------------------------------------------------


class MaloUniquenessConfig(RuleConfig):
    scope: Literal["dataset", "division"] = "dataset"
    # A MaLo-ID is assigned once and permanently (BDEW guide 1.0, chapters 3.1 and 3.2). Set this to
    # true if the source delivers time slices of one Marktlokation as separate records.
    only_overlapping_validity: bool = False


def check_malo_uniqueness(ctx: RuleContext) -> Iterator[Finding]:
    cfg = config(ctx, MaloUniquenessConfig)
    groups: dict[tuple[Any, ...], list[Record]] = defaultdict(list)
    for malo in ctx.view.all(E.MARKET_LOCATION):
        if has_malo_format(malo.get("malo_id")):
            division = malo.get("division") if cfg.scope == "division" else None
            groups[malo["malo_id"], division].append(malo)
    for group in groups.values():
        if cfg.only_overlapping_validity:
            clusters = list(overlapping_groups(group, "malo_key"))
        else:
            clusters = [sorted(group, key=lambda r: str(r["malo_key"]))] if len(group) > 1 else []
        # One record can be in one cluster only, so (record, field) stays unique.
        for cluster in clusters:
            keys = [key_of(E.MARKET_LOCATION, r) for r in cluster]
            for key in keys[1:]:
                others = [k for k in keys if k != key]
                yield Finding(
                    entity_type=E.MARKET_LOCATION,
                    entity_id=key,
                    field="malo_id",
                    description=f"{title(E.MARKET_LOCATION, key)}: Die Marktlokations-ID ist mehrfach "
                    f"vergeben, auch bei {key_list(others)}.",
                    evidence={"other_records": others[:20], "group_size": len(keys), "scope": cfg.scope},
                )


SPECS = (
    rule(
        "DQ-002",
        "Mögliche Dubletten bei Geschäftspartnern",
        category=RuleCategory.UNIQUENESS,
        severity=Severity.MEDIUM,
        entity_types=[E.BUSINESS_PARTNER],
        description_de="Sucht Geschäftspartner, die möglicherweise dieselbe Person oder Organisation "
        "beschreiben. Verlangt werden ein ähnlicher Name und zusätzlich dieselbe Adresse, E-Mail oder "
        "Telefonnummer. Der Wert ist eine Ähnlichkeit, keine Wahrscheinlichkeit. Die Entscheidung trifft "
        "immer ein Mensch.",
        guidance_de="Beide Datensätze vergleichen. Nur bei bestätigter Dublette zusammenführen, "
        "abhängige Vertragskonten vorher prüfen.",
        check=check_duplicate_partners,
        config_model=DuplicateConfig,
    ),
    rule(
        "DQ-013",
        "Eindeutige Marktlokations-ID",
        category=RuleCategory.UNIQUENESS,
        severity=Severity.HIGH,
        entity_types=[E.MARKET_LOCATION],
        description_de="Meldet Marktlokationen, deren formal gültige Marktlokations-ID bei mehreren "
        "Datensätzen vorkommt. Eine ID wird nur einmal und dauerhaft vergeben, deshalb zählen auch "
        "getrennte Zeiträume. Führt der Bestand Zeitscheiben derselben Marktlokation als eigene "
        "Datensätze, lässt sich die Prüfung auf überlappende Gültigkeit beschränken. Der Datensatz mit "
        "dem kleinsten Schlüssel wird nicht gemeldet; das ist keine Aussage darüber, welcher Datensatz "
        "richtig ist.",
        guidance_de="Richtige Zuordnung der ID mit dem Netzbetreiber klären und die übrigen Datensätze "
        "berichtigen.",
        check=check_malo_uniqueness,
        config_model=MaloUniquenessConfig,
    ),
)
