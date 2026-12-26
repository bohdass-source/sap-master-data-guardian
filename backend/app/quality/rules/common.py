"""Building blocks shared by all rule modules."""

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domain.catalog import CATALOG
from app.domain.dataset_view import Record, is_blank
from app.domain.enums import EntityType, RuleCategory, Severity
from app.quality.types import Finding, RuleCheck, RuleContext, RuleDefinition
from app.schemas.profiles import ProfileConfig

E = EntityType


class RuleConfig(BaseModel):
    """Base of all rule configurations. Unknown keys are rejected so that typing errors show up."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class NoConfig(RuleConfig):
    pass


# Which entity types a rule really looks at with this configuration and profile.
Examined = Callable[[Mapping[str, Any], ProfileConfig], Collection[EntityType]]


@dataclass(frozen=True, slots=True)
class RuleSpec:
    definition: RuleDefinition
    config_model: type[RuleConfig]
    examined: Examined | None = None  # default: all entity types of the definition


def rule(
    code: str,
    name_de: str,
    *,
    category: RuleCategory,
    severity: Severity,
    entity_types: Iterable[EntityType],
    description_de: str,
    guidance_de: str,
    check: RuleCheck,
    config_model: type[RuleConfig] = NoConfig,
    examined: Examined | None = None,
) -> RuleSpec:
    definition = RuleDefinition(
        code=code,
        name_de=name_de,
        description_de=description_de,
        entity_types=tuple(entity_types),
        category=category,
        severity=severity,
        remediation_guidance=guidance_de,
        check=check,
        default_config=config_model().model_dump(mode="json"),
    )
    return RuleSpec(definition, config_model, examined)


def config[C: RuleConfig](ctx: RuleContext, model: type[C]) -> C:
    """Typed configuration; keys missing in an older stored version get their default."""
    return model.model_validate(dict(ctx.config))


def known_fields(entity_type: EntityType, names: list[str]) -> list[str]:
    unknown = sorted(set(names) - set(CATALOG[entity_type].field_names))
    if unknown:
        raise ValueError(f"unbekannte Felder: {', '.join(unknown)}")
    return list(dict.fromkeys(names))


def key_of(entity_type: EntityType, record: Record) -> str:
    return str(record[CATALOG[entity_type].key])


def title(entity_type: EntityType, key: str) -> str:
    """„Vertrag V-100“ - the beginning of every finding description."""
    return f"{CATALOG[entity_type].label_de} {key}"


def label(entity_type: EntityType, field: str) -> str:
    return f"„{CATALOG[entity_type].field(field).label_de}“"


def blank_field(entity_type: EntityType, record: Record, field: str) -> Finding:
    key = key_of(entity_type, record)
    return Finding(
        entity_type=entity_type,
        entity_id=key,
        field=field,
        description=f"{title(entity_type, key)}: Das Pflichtfeld {label(entity_type, field)} ist leer.",
        evidence={"reason": "blank"},
    )


def blank_fields(entity_type: EntityType, record: Record, fields: Iterable[str]) -> Iterator[Finding]:
    return (blank_field(entity_type, record, f) for f in fields if is_blank(record.get(f)))


def missing_reference(
    ctx: RuleContext, entity_type: EntityType, record: Record, field: str, target: EntityType
) -> Finding | None:
    """Finding when the reference is blank or names a record that does not exist."""
    reference = record.get(field)
    if ctx.view.exists(target, reference):
        return None
    key = key_of(entity_type, record)
    blank = is_blank(reference)
    name = CATALOG[target].label_de
    problem = "ist leer" if blank else f"verweist auf „{reference}“, dieser Schlüssel ist nicht vorhanden"
    return Finding(
        entity_type=entity_type,
        entity_id=key,
        field=field,
        description=f"{title(entity_type, key)}: Die Referenz {label(entity_type, field)} {problem} "
        f"(erwartet: {name}).",
        evidence={"reference": None if blank else reference, "reason": "blank" if blank else "not_found"},
    )


def key_list(keys: Collection[str], limit: int = 5) -> str:
    """„A, B, C und 4 weitere“"""
    shown = ", ".join(list(keys)[:limit])
    return shown if len(keys) <= limit else f"{shown} und {len(keys) - limit} weitere"
