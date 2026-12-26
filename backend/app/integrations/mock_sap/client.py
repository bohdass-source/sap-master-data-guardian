"""Adapter for the mock source system in `server.py`."""

import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import UpstreamError
from app.domain.enums import EntityType
from app.integrations.base import SAPDataSourceAdapter
from app.integrations.mock_sap import SERVICE_NAME
from app.integrations.read_only_http import ReadOnlyHttpClient

MAX_PAGES = 1_000


class MockSAPAdapter(SAPDataSourceAdapter):
    name = "mock_sap"

    def __init__(
        self,
        settings: Settings,
        *,
        page_size: int = 200,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = ReadOnlyHttpClient(
            settings.mock_sap_url,
            settings.mock_sap_token.get_secret_value(),
            transport=transport,
            sleep=sleep,
        )
        self._page_size = page_size
        self._max_rows = settings.max_rows_per_file

    def available_entities(self) -> tuple[EntityType, ...]:
        payload = self._http.get_json("/mock/master-data", {})
        offered = payload.get("entities") if isinstance(payload, dict) else None
        if not isinstance(offered, list):
            raise UpstreamError("Das Quellsystem hat eine unerwartete Antwort geliefert.")
        return tuple(et for et in EntityType if et.value in offered)

    def fetch(self, entity_type: EntityType) -> Iterator[dict[str, Any]]:
        received = 0
        for page in range(1, MAX_PAGES + 1):
            payload = self._http.get_json(
                f"/mock/master-data/{entity_type.value}", {"page": page, "page_size": self._page_size}
            )
            items = payload.get("items") if isinstance(payload, dict) else None
            if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
                raise UpstreamError("Das Quellsystem hat eine unerwartete Antwort geliefert.")
            received += len(items)
            if received > self._max_rows:
                raise UpstreamError(
                    f"Das Quellsystem liefert mehr als {self._max_rows} Datensätze je Tabelle."
                )
            yield from items
            if not payload.get("has_more"):
                if received != payload.get("total"):
                    raise UpstreamError("Das Quellsystem hat nicht alle Datensätze geliefert.")
                return
        raise UpstreamError("Das Quellsystem liefert zu viele Seiten.")

    def close(self) -> None:
        self._http.close()


def is_reachable(settings: Settings, transport: httpx.BaseTransport | None = None) -> bool:
    """Short probe for the list of sources; sends no token."""
    try:
        with httpx.Client(timeout=1.0, transport=transport) as client:
            response = client.get(f"{settings.mock_sap_url.rstrip('/')}/health")
            return response.status_code == httpx.codes.OK and response.json().get("service") == SERVICE_NAME
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, AttributeError):
        return False
