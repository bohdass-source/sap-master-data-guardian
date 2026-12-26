"""Validity: DQ-006, DQ-012, DQ-018."""

from collections.abc import Iterator

from app.core.clock import format_date
from app.domain.catalog import CATALOG
from app.domain.dataset_view import Record, is_blank
from app.domain.enums import EntityType, RuleCategory, Severity
from app.quality import identifiers
from app.quality.intervals import has_reversed_range, interval_of
from app.quality.rules.common import E, RuleConfig, blank_field, config, key_of, label, rule, title
from app.quality.types import Finding, RuleContext


def _reversed_range(entity_type: EntityType, record: Record) -> Finding:
    key = key_of(entity_type, record)
    start, end = record["valid_from"], record["valid_to"]
    return Finding(
        entity_type=entity_type,
        entity_id=key,
        field="valid_to",
        description=f"{title(entity_type, key)}: Das Gültigkeitsende {format_date(end)} liegt vor dem "
        f"Beginn {format_date(start)}.",
        evidence={"reason": "reversed", "valid_from": start.isoformat(), "valid_to": end.isoformat()},
    )


# --- DQ-006 ---------------------------------------------------------------------------------------


def check_contract_period(ctx: RuleContext) -> Iterator[Finding]:
    for contract in ctx.view.all(E.CONTRACT):
        if contract.get("valid_from") is None:
            yield blank_field(E.CONTRACT, contract, "valid_from")
        elif has_reversed_range(contract):
            yield _reversed_range(E.CONTRACT, contract)


# --- DQ-012 ---------------------------------------------------------------------------------------


class MaloIdConfig(RuleConfig):
    verify_check_digit: bool = True


def check_malo_id(ctx: RuleContext) -> Iterator[Finding]:
    verify_check_digit = config(ctx, MaloIdConfig).verify_check_digit
    for malo in ctx.view.all(E.MARKET_LOCATION):
        value = malo.get("malo_id")
        if is_blank(value):
            yield blank_field(E.MARKET_LOCATION, malo, "malo_id")
            continue
        key = key_of(E.MARKET_LOCATION, malo)
        name = label(E.MARKET_LOCATION, "malo_id")
        if not identifiers.has_malo_format(value):
            yield Finding(
                entity_type=E.MARKET_LOCATION,
                entity_id=key,
                field="malo_id",
                description=f"{title(E.MARKET_LOCATION, key)}: {name} muss aus genau 11 Ziffern bestehen "
                "und darf nicht mit 0 beginnen.",
                evidence={
                    "reason": "format",
                    "length": len(str(value)),
                    "digits_only": str(value).isascii() and str(value).isdigit(),
                    "leading_zero": str(value).startswith("0"),
                },
            )
        elif verify_check_digit and not identifiers.malo_check_digit_ok(value):
            yield Finding(
                entity_type=E.MARKET_LOCATION,
                entity_id=key,
                field="malo_id",
                description=f"{title(E.MARKET_LOCATION, key)}: Die Prüfziffer im Feld {name} ist falsch.",
                evidence={"reason": "check_digit"},
            )


# --- DQ-018 ---------------------------------------------------------------------------------------

_DATED = (
    E.INSTALLATION,
    E.DEVICE,
    E.POINT_OF_DELIVERY,
    E.MARKET_LOCATION,
    E.METERING_LOCATION,
    E.LOCATION_ASSIGNMENT,
    E.POD_ASSIGNMENT,
)
# (child, reference field, parent)
_CONTAINED: tuple[tuple[EntityType, str, EntityType], ...] = (
    (E.CONTRACT, "installation_number", E.INSTALLATION),
    (E.LOCATION_ASSIGNMENT, "malo_key", E.MARKET_LOCATION),
    (E.LOCATION_ASSIGNMENT, "melo_key", E.METERING_LOCATION),
)


def check_validity_periods(ctx: RuleContext) -> Iterator[Finding]:
    for entity_type in _DATED:
        for record in ctx.view.all(entity_type):
            if has_reversed_range(record):
                yield _reversed_range(entity_type, record)
    for child_type, field, parent_type in _CONTAINED:
        for child in ctx.view.all(child_type):
            parent = ctx.view.get(parent_type, child.get(field))
            if parent is not None and (finding := _outside(child_type, child, parent_type, parent)):
                yield finding


def _outside(
    child_type: EntityType, child: Record, parent_type: EntityType, parent: Record
) -> Finding | None:
    """Only comparable ranges count: unusable ones are reported by DQ-006 or part (a) of this rule."""
    inner, outer = interval_of(child), interval_of(parent, open_start=True)
    if inner is None or outer is None:
        return None
    if inner[0] < outer[0]:
        field, problem = "valid_from", "beginnt vor der Gültigkeit"
    elif inner[1] > outer[1]:
        field, problem = "valid_to", "endet nach der Gültigkeit"
    else:
        return None
    key, parent_key = key_of(child_type, child), key_of(parent_type, parent)
    return Finding(
        entity_type=child_type,
        entity_id=key,
        field=field,
        discriminator=parent_type.value,
        description=f"{title(child_type, key)} {problem} des übergeordneten Objekts "
        f"({CATALOG[parent_type].label_de} {parent_key}).",
        evidence={
            "reason": "outside_parent",
            "parent_entity": parent_type.value,
            "parent": parent_key,
            field: _iso(child, field),
            f"parent_{field}": _iso(parent, field),
        },
    )


def _iso(record: Record, field: str) -> str | None:
    value = record.get(field)
    return None if value is None else str(value.isoformat())


SPECS = (
    rule(
        "DQ-006",
        "Vertragslaufzeit",
        category=RuleCategory.VALIDITY,
        severity=Severity.HIGH,
        entity_types=[E.CONTRACT],
        description_de="Prüft, ob der Vertragsbeginn gefüllt ist und das Ende nicht vor dem Beginn liegt. "
        "Ein leeres Ende bedeutet unbefristet.",
        guidance_de="Vertragsdaten anhand des Vertrags oder der letzten Abrechnung berichtigen.",
        check=check_contract_period,
    ),
    rule(
        "DQ-012",
        "Format und Prüfziffer der Marktlokations-ID",
        category=RuleCategory.VALIDITY,
        severity=Severity.HIGH,
        entity_types=[E.MARKET_LOCATION],
        description_de="Prüft, ob die Marktlokations-ID gefüllt ist, aus genau 11 Ziffern besteht, nicht mit "
        "0 beginnt und eine richtige Prüfziffer hat (Verfahren nach BDEW-Anwendungshilfe). Die Regel sagt "
        "nichts darüber, ob die ID tatsächlich vergeben wurde.",
        guidance_de="ID aus der Marktkommunikation oder beim Netzbetreiber ermitteln. Keine ID selbst "
        "bilden.",
        check=check_malo_id,
        config_model=MaloIdConfig,
    ),
    rule(
        "DQ-018",
        "Gültigkeitszeiträume",
        category=RuleCategory.VALIDITY,
        severity=Severity.MEDIUM,
        entity_types=[E.CONTRACT, *_DATED],
        description_de="Meldet Datensätze, deren Gültigkeit vor ihrem Beginn endet. Meldet außerdem "
        "Verträge, die außerhalb der Gültigkeit ihrer Anlage liegen, und Zuordnungen, die außerhalb der "
        "Gültigkeit ihrer Markt- oder Messlokation liegen. Ein leeres Ende bedeutet unbefristet.",
        guidance_de="Prüfen, welcher der beiden Zeiträume falsch ist, und diesen berichtigen.",
        check=check_validity_periods,
    ),
)
