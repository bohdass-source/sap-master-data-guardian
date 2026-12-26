"""Fictional demo data, generated in memory."""

from collections.abc import Iterator
from typing import Any

from app.demo.generator import DEFAULT_SEED, generate_clean, generate_corrupted
from app.domain.enums import EntityType
from app.integrations.base import SAPDataSourceAdapter


class SyntheticAdapter(SAPDataSourceAdapter):
    def __init__(self, *, corrupted: bool, seed: int = DEFAULT_SEED) -> None:
        self.name = "synthetic_corrupted" if corrupted else "synthetic_clean"
        self._records = generate_corrupted(seed)[0] if corrupted else generate_clean(seed)

    def available_entities(self) -> tuple[EntityType, ...]:
        return tuple(EntityType)

    def fetch(self, entity_type: EntityType) -> Iterator[dict[str, Any]]:
        return (dict(row) for row in self._records[entity_type])
