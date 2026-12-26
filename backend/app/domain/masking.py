"""Masking of personal data. Which fields are personal is defined in the catalogue."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from app.domain.catalog import pii_fields
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType


def mask_value(value: Any) -> Any:
    """Keep the first character so that reviewers can still tell records apart; hide the length."""
    return value if is_blank(value) else f"{str(value).strip()[0]}•••"


def mask_record(entity_type: EntityType, record: Mapping[str, Any]) -> dict[str, Any]:
    hidden = pii_fields(entity_type)
    return {k: mask_value(v) if k in hidden else v for k, v in record.items()}


def json_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Dates as ISO strings, everything else unchanged."""
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in record.items()}


def visible_record(entity_type: EntityType, record: Mapping[str, Any], *, unmask: bool) -> dict[str, Any]:
    return json_record(record if unmask else mask_record(entity_type, record))
