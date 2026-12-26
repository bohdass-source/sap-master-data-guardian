"""Small HTTP client for remote sources that can only send GET requests.

Bounded in every direction: timeouts, attempts, waiting time, response size. Redirects are not
followed, so the bearer token cannot leave the configured host. Neither URLs nor response
bodies are logged or shown, because they could contain master data or internal host names.
"""

import json
import logging
import random
import ssl
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from app.core.errors import UpstreamError

log = logging.getLogger("app.integrations")

MAX_ATTEMPTS = 4
MAX_WAIT_SECONDS = 30.0
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class ReadOnlyHttpClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_seconds: float = 30.0,
        verify: ssl.SSLContext | bool = True,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._sleep = sleep
        self._max_response_bytes = max_response_bytes
        self._client = httpx.Client(
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 10.0)),
            follow_redirects=False,
            verify=verify,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def get_json(self, path: str, params: Mapping[str, str | int]) -> Any:
        """GET with bounded retries for rate limits, server errors and connection problems."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            retry_after: str | None = None
            try:
                with self._client.stream("GET", self._base_url + path, params=dict(params)) as response:
                    if response.status_code == httpx.codes.OK:
                        return self._read_json(response)
                    status = response.status_code
                    retry_after = response.headers.get("Retry-After")
                problem = f"status {status}"
                if status not in _RETRY_STATUS:
                    raise _status_error(status)
            except httpx.RequestError as exc:
                problem = type(exc).__name__
            log.warning("source request failed (%s), attempt %d of %d", problem, attempt, MAX_ATTEMPTS)
            if attempt < MAX_ATTEMPTS:
                self._sleep(_wait_seconds(attempt, retry_after))
        raise UpstreamError("Das Quellsystem antwortet nicht. Bitte später erneut versuchen.")

    def _read_json(self, response: httpx.Response) -> Any:
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > self._max_response_bytes:
                raise UpstreamError("Die Antwort des Quellsystems ist zu groß.")
        try:
            return json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise UpstreamError("Das Quellsystem hat kein gültiges JSON geliefert.") from exc


def _status_error(status: int) -> UpstreamError:
    if status in (401, 403):
        return UpstreamError("Das Quellsystem hat die Anmeldung abgelehnt. Bitte das Zugriffstoken prüfen.")
    if 300 <= status < 400:
        return UpstreamError("Das Quellsystem leitet weiter. Weiterleitungen werden nicht verfolgt.")
    return UpstreamError(f"Das Quellsystem hat die Anfrage abgelehnt (HTTP {status}).")


def _wait_seconds(attempt: int, retry_after: str | None) -> float:
    """Retry-After (seconds or HTTP date) when given, otherwise exponential backoff with jitter."""
    requested = _parse_retry_after(retry_after)
    if requested is None:
        requested = 0.5 * 2 ** (attempt - 1) + random.uniform(0, 0.25)  # noqa: S311 - jitter only
    return min(max(requested, 0.0), MAX_WAIT_SECONDS)


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    if value.strip().isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return (moment - datetime.now(UTC)).total_seconds()
