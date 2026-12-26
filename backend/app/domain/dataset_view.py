"""In-memory, read-only view of one dataset snapshot used by all analysis code.

Keeping the engine free of SQL makes every rule testable with plain dictionaries.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from functools import cached_property
from typing import Any

from app.domain.catalog import CATALOG
from app.domain.enums import EntityType

type Record = Mapping[str, Any]


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


class DatasetView:
    def __init__(self, records: Mapping[EntityType, Sequence[Record]]) -> None:
        self._records: dict[EntityType, tuple[Record, ...]] = {
            et: tuple(records.get(et, ())) for et in EntityType
        }
        self._groups: dict[tuple[EntityType, str], dict[Any, list[Record]]] = {}

    def all(self, entity_type: EntityType) -> tuple[Record, ...]:
        return self._records[entity_type]

    def count(self, entity_type: EntityType) -> int:
        return len(self._records[entity_type])

    @property
    def total(self) -> int:
        return sum(len(rows) for rows in self._records.values())

    @cached_property
    def _index(self) -> dict[EntityType, dict[str, Record]]:
        return {et: {r[CATALOG[et].key]: r for r in rows} for et, rows in self._records.items()}

    def get(self, entity_type: EntityType, key: Any) -> Record | None:
        """Look a record up by its business key; blank keys never match."""
        return None if is_blank(key) else self._index[entity_type].get(key)

    def exists(self, entity_type: EntityType, key: Any) -> bool:
        return self.get(entity_type, key) is not None

    def group_by(self, entity_type: EntityType, field: str) -> Mapping[Any, Sequence[Record]]:
        """Records grouped by a field value; records with a blank value are left out."""
        cache_key = (entity_type, field)
        if cache_key not in self._groups:
            groups: dict[Any, list[Record]] = defaultdict(list)
            for record in self._records[entity_type]:
                if not is_blank(record.get(field)):
                    groups[record[field]].append(record)
            self._groups[cache_key] = dict(groups)
        return self._groups[cache_key]

    @staticmethod
    def from_pairs(pairs: Iterable[tuple[EntityType, Record]]) -> "DatasetView":
        grouped: dict[EntityType, list[Record]] = defaultdict(list)
        for entity_type, record in pairs:
            grouped[entity_type].append(record)
        return DatasetView(grouped)
