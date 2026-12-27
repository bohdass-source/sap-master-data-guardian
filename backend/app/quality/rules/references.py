"""Referential integrity: DQ-003, DQ-004, DQ-005, DQ-008, DQ-009, DQ-010, DQ-019."""

from collections.abc import Collection, Iterator, Mapping
from functools import partial
from typing import Annotated, Any

from pydantic import AfterValidator, Field

from app.domain.catalog import CATALOG
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, MarketObjectType, RuleCategory, Severity
from app.quality.rules.common import (
    E,
    RuleConfig,
    RuleSpec,
    blank_field,
    config,
    key_of,
    missing_reference,
    rule,
    title,
)
from app.quality.types import Finding, RuleContext
from app.schemas.profiles import ProfileConfig

MARKET_OBJECTS: dict[str, EntityType] = {
    MarketObjectType.MALO: E.MARKET_LOCATION,
    MarketObjectType.MELO: E.METERING_LOCATION,
}


def check_reference(
    ctx: RuleContext, *, entity_type: EntityType, field: str, target: EntityType
) -> Iterator[Finding]:
    for record in ctx.view.all(entity_type):
        if finding := missing_reference(ctx, entity_type, record, field, target):
            yield finding


def _reference_rule(code: str, entity_type: EntityType, field: str, severity: Severity) -> RuleSpec:
    definition = CATALOG[entity_type]
    target = definition.field(field).ref
    if target is None:
        raise ValueError(f"{entity_type}.{field} is not a reference")
    child, parent = definition.label_de, CATALOG[target].label_de
    return rule(
        code,
        f"{child}: gültige Referenz auf {parent}",
        category=RuleCategory.REFERENTIAL_INTEGRITY,
        severity=severity,
        entity_types=[entity_type],
        description_de=f"Prüft, ob das Feld „{definition.field(field).label_de}“ gefüllt ist und auf einen "
        f"Datensatz der Gruppe „{CATALOG[target].label_de_plural}“ in derselben Datenversion verweist.",
        guidance_de=f"Richtigen Schlüssel ({parent}) ermitteln und eintragen oder den fehlenden Datensatz "
        "nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.",
        check=partial(check_reference, entity_type=entity_type, field=field, target=target),
    )


# --- DQ-019 ---------------------------------------------------------------------------------------

_OTHER_REFERENCES: tuple[tuple[EntityType, str], ...] = (
    (E.DEVICE, "device_location_number"),
    (E.DEVICE, "installation_number"),
    (E.POINT_OF_DELIVERY, "installation_number"),
    (E.LOCATION_ASSIGNMENT, "malo_key"),
    (E.LOCATION_ASSIGNMENT, "melo_key"),
    (E.POD_ASSIGNMENT, "pod_key"),
)

# entity type -> all (child type, reference field) of which at least one must point to the record
_DEPENDANTS: dict[EntityType, tuple[tuple[EntityType, str], ...]] = {
    E.BUSINESS_PARTNER: ((E.CONTRACT_ACCOUNT, "partner_number"),),
    E.CONTRACT_ACCOUNT: ((E.CONTRACT, "account_number"),),
    E.CONNECTION_OBJECT: (
        (E.PREMISE, "connection_object_number"),
        (E.DEVICE_LOCATION, "connection_object_number"),
    ),
    E.PREMISE: ((E.INSTALLATION, "premise_number"),),
    E.POINT_OF_DELIVERY: ((E.POD_ASSIGNMENT, "pod_key"),),
}


def _supported(value: list[EntityType]) -> list[EntityType]:
    if unsupported := [v.value for v in value if v not in _DEPENDANTS]:
        raise ValueError(f"nicht unterstützt: {', '.join(unsupported)}")
    return list(dict.fromkeys(value))


class OrphanConfig(RuleConfig):
    isolated: Annotated[list[EntityType], AfterValidator(_supported)] = Field(default=list(_DEPENDANTS))
    # SAP creates a device at goods receipt, before it is installed.
    allow_uninstalled_devices: bool = True


def check_orphans(ctx: RuleContext) -> Iterator[Finding]:
    cfg = config(ctx, OrphanConfig)
    in_stock = _uninstalled_devices(ctx) if cfg.allow_uninstalled_devices else frozenset()
    for entity_type, field in _OTHER_REFERENCES:
        target = CATALOG[entity_type].field(field).ref
        assert target is not None  # noqa: S101 - fixed table above
        for finding in check_reference(ctx, entity_type=entity_type, field=field, target=target):
            if entity_type is not E.DEVICE or finding.entity_id not in in_stock:
                yield finding
    yield from _market_object_references(ctx)
    for entity_type in cfg.isolated:
        yield from _isolated(ctx, entity_type)


def _uninstalled_devices(ctx: RuleContext) -> frozenset[str]:
    return frozenset(
        key_of(E.DEVICE, d)
        for d in ctx.view.all(E.DEVICE)
        if is_blank(d.get("device_location_number")) and is_blank(d.get("installation_number"))
    )


def _market_object_references(ctx: RuleContext) -> Iterator[Finding]:
    for record in ctx.view.all(E.POD_ASSIGNMENT):
        target = MARKET_OBJECTS.get(str(record.get("market_object_type") or "").strip())
        if target is None:
            # Without the type the key cannot be resolved, so the type is what has to be fixed.
            yield blank_field(E.POD_ASSIGNMENT, record, "market_object_type")
        elif finding := missing_reference(ctx, E.POD_ASSIGNMENT, record, "market_object_key", target):
            yield finding


def _isolated(ctx: RuleContext, entity_type: EntityType) -> Iterator[Finding]:
    dependants = _DEPENDANTS[entity_type]
    groups = [ctx.view.group_by(child, field) for child, field in dependants]
    names = " und ".join(f"„{CATALOG[child].label_de_plural}“" for child, _ in dependants)
    for record in ctx.view.all(entity_type):
        key = key_of(entity_type, record)
        if not any(key in group for group in groups):
            yield Finding(
                entity_type=entity_type,
                entity_id=key,
                description=f"{title(entity_type, key)}: Der Datensatz ist isoliert. In {names} verweist "
                "kein Datensatz darauf.",
                evidence={"reason": "isolated", "expected": [child.value for child, _ in dependants]},
                proposed_action="Klären, ob abhängige Datensätze fehlen oder ob der Datensatz nicht "
                "mehr benötigt wird und aus dem Migrationsumfang fallen kann.",
            )


def _examined_orphans(cfg: Mapping[str, Any], _: ProfileConfig) -> Collection[EntityType]:
    referencing = {entity_type for entity_type, _ in _OTHER_REFERENCES}
    return referencing | set(OrphanConfig.model_validate(dict(cfg)).isolated)


SPECS = (
    _reference_rule("DQ-003", E.CONTRACT_ACCOUNT, "partner_number", Severity.CRITICAL),
    _reference_rule("DQ-004", E.CONTRACT, "account_number", Severity.CRITICAL),
    _reference_rule("DQ-005", E.CONTRACT, "installation_number", Severity.CRITICAL),
    _reference_rule("DQ-008", E.DEVICE_LOCATION, "connection_object_number", Severity.HIGH),
    _reference_rule("DQ-009", E.PREMISE, "connection_object_number", Severity.CRITICAL),
    _reference_rule("DQ-010", E.INSTALLATION, "premise_number", Severity.CRITICAL),
    rule(
        "DQ-019",
        "Verwaiste und isolierte Datensätze",
        category=RuleCategory.REFERENTIAL_INTEGRITY,
        severity=Severity.HIGH,
        entity_types=[
            E.BUSINESS_PARTNER,
            E.CONTRACT_ACCOUNT,
            E.CONNECTION_OBJECT,
            E.PREMISE,
            E.DEVICE,
            E.POINT_OF_DELIVERY,
            E.LOCATION_ASSIGNMENT,
            E.POD_ASSIGNMENT,
        ],
        description_de="Meldet leere oder nicht auflösbare Referenzen von Geräten, Zählpunkten und "
        "Zuordnungen, die keine andere Regel prüft. Geräte ohne Geräteplatz und ohne Anlage gelten als "
        "nicht eingebaut und werden nicht gemeldet; das ist einstellbar. Meldet außerdem isolierte "
        "Datensätze, auf die kein abhängiger Datensatz verweist, zum Beispiel Geschäftspartner ohne "
        "Vertragskonto. Welche Gruppen auf Isolation geprüft werden, ist konfigurierbar.",
        guidance_de="Richtigen Schlüssel ermitteln und eintragen oder den fehlenden Datensatz nachliefern.",
        check=check_orphans,
        config_model=OrphanConfig,
        examined=_examined_orphans,
    ),
)
