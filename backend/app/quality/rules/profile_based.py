"""Rules driven by the migration profile: DQ-020, DQ-021."""

from collections.abc import Collection, Iterator, Mapping
from typing import Any

from app.core.clock import format_date
from app.domain.catalog import CATALOG
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, RuleCategory, Severity
from app.quality.rules.common import E, key_of, label, rule, title
from app.quality.types import Finding, RuleContext
from app.schemas.profiles import ProfileConfig

_ADDRESS = {"street", "house_number", "postal_code", "city"}

# Blank values that DQ-001, 006, 012, 016, 017 or 019 already report. All fields declared as
# references are covered as well (DQ-003 to 005, 008 to 010, 019).
_COVERED: dict[EntityType, set[str]] = {
    E.BUSINESS_PARTNER: {"partner_type", "organization_name", "first_name", "last_name", *_ADDRESS},
    E.CONNECTION_OBJECT: _ADDRESS,
    E.CONTRACT: {"valid_from"},
    E.DEVICE: {"serial_number", "device_type", "manufacturer", "register_count"},
    E.MARKET_LOCATION: {"malo_id"},
    E.POD_ASSIGNMENT: {"market_object_type", "market_object_key"},
}


def fields_to_check(profile: ProfileConfig) -> dict[EntityType, list[str]]:
    result = {}
    for entity_type, names in profile.required_fields.items():
        definition = CATALOG[entity_type]
        covered = _COVERED.get(entity_type, set()) | {f.name for f in definition.references}
        if remaining := [n for n in dict.fromkeys(names) if n not in covered]:
            result[entity_type] = remaining
    return result


def check_required_fields(ctx: RuleContext) -> Iterator[Finding]:
    for entity_type, fields in fields_to_check(ctx.profile).items():
        for record in ctx.view.all(entity_type):
            for field in fields:
                if is_blank(record.get(field)):
                    key = key_of(entity_type, record)
                    yield Finding(
                        entity_type=entity_type,
                        entity_id=key,
                        field=field,
                        description=f"{title(entity_type, key)}: Das Feld {label(entity_type, field)} ist "
                        "leer, wird vom gewählten Migrationsprofil aber verlangt.",
                        evidence={"reason": "blank"},
                    )


_WITH_CHANGE_DATE = tuple(et for et, d in CATALOG.items() if "changed_on" in d.field_names)


def check_age(ctx: RuleContext) -> Iterator[Finding]:
    limit = ctx.profile.max_record_age_days
    if limit is None:
        return
    for entity_type in _WITH_CHANGE_DATE:
        for record in ctx.view.all(entity_type):
            changed_on = record.get("changed_on")
            age = None if changed_on is None else (ctx.as_of - changed_on).days
            if age is not None and age <= limit:
                continue
            key = key_of(entity_type, record)
            if changed_on is None:
                problem = "Das Datum der letzten Änderung ist leer, die Aktualität ist nicht prüfbar."
            else:
                problem = (
                    f"Letzte Änderung am {format_date(changed_on)}, das liegt {age} Tage vor dem Stichtag "
                    f"(Grenze des Profils: {limit} Tage)."
                )
            yield Finding(
                entity_type=entity_type,
                entity_id=key,
                field="changed_on",
                description=f"{title(entity_type, key)}: {problem}",
                evidence={
                    "reason": "blank" if changed_on is None else "outdated",
                    "changed_on": None if changed_on is None else changed_on.isoformat(),
                    "age_days": age,
                    "max_age_days": limit,
                },
            )


def _examined_required(_: Mapping[str, Any], profile: ProfileConfig) -> Collection[EntityType]:
    return fields_to_check(profile)


def _examined_age(_: Mapping[str, Any], profile: ProfileConfig) -> Collection[EntityType]:
    return () if profile.max_record_age_days is None else _WITH_CHANGE_DATE


SPECS = (
    rule(
        "DQ-020",
        "Pflichtfelder des Migrationsprofils",
        category=RuleCategory.MIGRATION_READINESS,
        severity=Severity.HIGH,
        entity_types=tuple(EntityType),
        description_de="Meldet leere Felder, die das gewählte Migrationsprofil verlangt und die keine "
        "andere Regel prüft. Referenzfelder, Namen, Adressen, Gerätedaten, Vertragsbeginn und "
        "Marktlokations-ID werden von ihren eigenen Regeln gemeldet und hier nicht doppelt aufgeführt.",
        guidance_de="Wert fachlich klären und ergänzen oder im Profil begründet auf das Pflichtfeld "
        "verzichten.",
        check=check_required_fields,
        examined=_examined_required,
    ),
    rule(
        "DQ-021",
        "Aktualität der Datensätze",
        category=RuleCategory.TIMELINESS,
        severity=Severity.LOW,
        entity_types=_WITH_CHANGE_DATE,
        description_de="Meldet Datensätze, deren letzte Änderung leer ist oder am Stichtag länger "
        "zurückliegt, als das Migrationsprofil erlaubt. Ohne Grenze im Profil prüft die Regel nichts.",
        guidance_de="Stichprobe mit der Fachabteilung abgleichen und die Aktualität bestätigen.",
        check=check_age,
        examined=_examined_age,
    ),
)
