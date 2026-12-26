"""Reads a directory with one file per entity type, for example data/synthetic/clean.

The directory comes from the operator (CLI, tests), never from a web request. Files pass the
same checks as uploads.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar

from app.core.config import Settings, get_settings
from app.domain.enums import EntityType
from app.integrations.base import SAPDataSourceAdapter, SourceNotAvailableError
from app.services.file_parsing import parse_file


class _LocalFilesAdapter(SAPDataSourceAdapter):
    extension: ClassVar[str]

    def __init__(self, directory: Path, settings: Settings | None = None) -> None:
        if not directory.is_dir():
            raise SourceNotAvailableError("Das Verzeichnis mit den Stammdatendateien wurde nicht gefunden.")
        self._directory = directory
        self._settings = settings or get_settings()

    def _path(self, entity_type: EntityType) -> Path:
        return self._directory / f"{entity_type.value}.{self.extension}"

    def available_entities(self) -> tuple[EntityType, ...]:
        return tuple(et for et in EntityType if self._path(et).is_file())

    def fetch(self, entity_type: EntityType) -> Iterator[dict[str, Any]]:
        path = self._path(entity_type)
        if not path.is_file():
            raise SourceNotAvailableError(f"Die Datei {path.name} fehlt im Verzeichnis.")
        for table in parse_file(path.name, None, path.read_bytes(), self._settings):
            if table.errors:
                raise SourceNotAvailableError(f"{path.name}: {table.errors[0]['message_de']}")
            for row in table.rows:
                yield dict(row.values)


class LocalCSVAdapter(_LocalFilesAdapter):
    name = "local_csv"
    extension = "csv"


class LocalJSONAdapter(_LocalFilesAdapter):
    name = "local_json"
    extension = "json"
