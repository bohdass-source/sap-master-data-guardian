"""Common interface of all data sources. Read-only by design: there is no write method."""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from types import TracebackType
from typing import Any, Self

from app.core.errors import ConflictError
from app.domain.enums import EntityType


class SourceNotAvailableError(ConflictError):
    """The source is not configured or not reachable; the message says what to do."""

    code = "source_not_available"


class SAPDataSourceAdapter(ABC):
    """Delivers master data in the field names of app.domain.catalog. Never changes the source."""

    name: str

    @abstractmethod
    def available_entities(self) -> tuple[EntityType, ...]:
        """Entity types this source can deliver, in load order."""

    @abstractmethod
    def fetch(self, entity_type: EntityType) -> Iterator[dict[str, Any]]:
        """Records of one entity type."""

    def close(self) -> None:  # noqa: B027 - optional hook, most sources hold no resources
        """Release connections."""

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        self.close()
