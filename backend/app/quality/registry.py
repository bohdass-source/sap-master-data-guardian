"""All rules by code, and validation of their configuration."""

from collections.abc import Collection, Mapping
from typing import Any

from pydantic import ValidationError

from app.domain.enums import EntityType
from app.quality.rules import (
    completeness,
    consistency,
    profile_based,
    references,
    uniqueness,
    validity,
)
from app.quality.rules.common import RuleSpec
from app.quality.types import ActiveRule, RuleDefinition
from app.schemas.profiles import ProfileConfig

_MODULES = (completeness, uniqueness, references, validity, consistency, profile_based)
_SPECS: dict[str, RuleSpec] = {
    spec.definition.code: spec
    for spec in sorted((s for m in _MODULES for s in m.SPECS), key=lambda s: s.definition.code)
}

RULES: dict[str, RuleDefinition] = {code: spec.definition for code, spec in _SPECS.items()}

_MESSAGES = {
    "extra_forbidden": "unbekannter Schlüssel",
    "bool_parsing": "erwartet wird true oder false",
    "bool_type": "erwartet wird true oder false",
    "list_type": "erwartet wird eine Liste",
    "string_type": "erwartet wird ein Text",
    "float_parsing": "erwartet wird eine Zahl",
    "float_type": "erwartet wird eine Zahl",
    "int_parsing": "erwartet wird eine ganze Zahl",
    "int_type": "erwartet wird eine ganze Zahl",
    "int_from_float": "erwartet wird eine ganze Zahl",
}


def validate_config(rule_code: str, configuration: Mapping[str, Any]) -> dict[str, Any]:
    """The complete configuration with defaults filled in. ValueError with a German reason if invalid."""
    spec = _SPECS.get(rule_code)
    if spec is None:
        raise ValueError(f"Unbekannte Regel: {rule_code}")
    try:
        return spec.config_model.model_validate(dict(configuration)).model_dump(mode="json")
    except ValidationError as exc:
        reasons = [f"{'.'.join(map(str, e['loc'])) or rule_code}: {_reason(e)}" for e in exc.errors()]
        raise ValueError("; ".join(reasons)) from exc


def _reason(error: Mapping[str, Any]) -> str:
    kind, context = error["type"], error.get("ctx", {})
    if kind == "value_error":  # raised by our own validators, already German
        return str(context["error"])
    if kind in ("greater_than_equal", "less_than_equal"):
        word = "mindestens" if kind == "greater_than_equal" else "höchstens"
        return f"der Wert muss {word} {context.get('ge', context.get('le'))} sein"
    if kind in ("literal_error", "enum"):
        return f"erlaubt sind {context['expected']}".replace(" or ", " oder ")
    return _MESSAGES.get(kind, "ungültiger Wert")


def examined_entity_types(rule: ActiveRule, profile: ProfileConfig) -> tuple[EntityType, ...]:
    """Entity types the rule looks at with this configuration and profile, in catalogue order."""
    spec = _SPECS[rule.definition.code]
    examined: Collection[EntityType] = rule.definition.entity_types
    if spec.examined is not None:
        examined = spec.examined(rule.config, profile)
    return tuple(et for et in EntityType if et in examined)
