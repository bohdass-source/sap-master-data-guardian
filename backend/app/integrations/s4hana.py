"""Read-only adapter for a customer system, driven completely by a customer JSON file.

There are no built-in SAP paths, field names or entity names: which interface exists, what it is
called and what its fields mean depends on the release and the customer project. The file named by
S4HANA_CONFIG_PATH describes it (see data/mapping_profiles/s4hana-adapter.example.json). The token
is not part of the file; it comes from S4HANA_TOKEN.

This adapter was never tested against an SAP system.
"""

import json
import ssl
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.core.config import Settings
from app.core.errors import UpstreamError
from app.domain.catalog import CATALOG
from app.domain.enums import EntityType
from app.integrations.base import SAPDataSourceAdapter, SourceNotAvailableError
from app.integrations.read_only_http import ReadOnlyHttpClient

NOT_CONFIGURED_DE = "Nicht konfiguriert: Es ist keine kundenspezifische Konfigurationsdatei hinterlegt."
MAX_CONFIG_BYTES = 1024 * 1024
MAX_PAGES = 5_000


def _no_placeholder(value: str) -> str:
    if "<" in value or ">" in value:
        raise ValueError("replace the placeholder")
    return value


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Pagination(_Config):
    """`offset`: number of records already read. `page`: page number, starting at `first_page`."""

    mode: Literal["offset", "page"]
    position_param: str = Field(min_length=1, max_length=100)
    size_param: str = Field(min_length=1, max_length=100)
    page_size: int = Field(default=500, ge=1, le=10_000)
    first_page: int = Field(default=1, ge=0, le=1)

    _checked = field_validator("position_param", "size_param")(_no_placeholder)


class EntityEndpoint(_Config):
    path: str = Field(description="path below base_url, starts with /")
    items_path: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="keys that lead to the list of records; [] = top level",
    )
    fields: dict[str, str] = Field(min_length=1, description="application field -> source field")
    query: dict[str, str] = Field(default_factory=dict, description="fixed query parameters")
    pagination: Pagination

    @field_validator("path")
    @classmethod
    def _relative_path(cls, value: str) -> str:
        _no_placeholder(value)
        parts = urlsplit(value)
        if not value.startswith("/") or value.startswith("//") or parts.query or parts.fragment:
            raise ValueError("path must start with a single / and have no query")
        if ".." in value.split("/") or "\\" in value:
            raise ValueError("path must not contain ..")
        return value

    @field_validator("fields")
    @classmethod
    def _source_fields(cls, value: dict[str, str]) -> dict[str, str]:
        for source in value.values():
            _no_placeholder(source)
        return value


class S4HANAConfig(_Config):
    description: str = ""
    base_url: str
    timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    ca_bundle_path: str | None = Field(default=None, description="additional private CA, PEM file")
    entities: dict[EntityType, EntityEndpoint] = Field(min_length=1)

    @field_validator("base_url")
    @classmethod
    def _https_only(cls, value: str) -> str:
        _no_placeholder(value)
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("base_url must use https")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("base_url must not contain credentials, query or fragment")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _known_fields(self) -> Self:
        for entity_type, endpoint in self.entities.items():
            definition = CATALOG[entity_type]
            if unknown := set(endpoint.fields) - set(definition.field_names):
                raise ValueError(f"unknown fields for {entity_type}: {sorted(unknown)}")
            if definition.key not in endpoint.fields:
                raise ValueError(f"{entity_type}: the key {definition.key} needs a source field")
        return self


def load_config(settings: Settings) -> S4HANAConfig:
    if not settings.s4hana_config_path:
        raise SourceNotAvailableError(NOT_CONFIGURED_DE)
    if settings.s4hana_token is None or not settings.s4hana_token.get_secret_value():
        raise SourceNotAvailableError("Nicht konfiguriert: Das Zugriffstoken fehlt (S4HANA_TOKEN).")
    path = Path(settings.s4hana_config_path)
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            raise SourceNotAvailableError("Die Konfigurationsdatei für S/4HANA ist zu groß.")
        content = json.loads(path.read_text(encoding="utf-8"))
        return S4HANAConfig.model_validate(content)
    except OSError as exc:
        raise SourceNotAvailableError("Die Konfigurationsdatei für S/4HANA ist nicht lesbar.") from exc
    except ValidationError as exc:
        places = sorted({".".join(map(str, e["loc"])) or "(Datei)" for e in exc.errors()})
        raise SourceNotAvailableError(
            f"Die Konfigurationsdatei für S/4HANA ist ungültig. Bitte prüfen: {', '.join(places[:10])}."
        ) from exc
    except ValueError as exc:
        raise SourceNotAvailableError("Die Konfigurationsdatei für S/4HANA ist kein gültiges JSON.") from exc


class S4HANAAdapter(SAPDataSourceAdapter):
    name = "s4hana"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = load_config(settings)
        token = settings.s4hana_token
        if token is None:  # load_config has checked it
            raise SourceNotAvailableError(NOT_CONFIGURED_DE)
        self._http = ReadOnlyHttpClient(
            self._config.base_url,
            token.get_secret_value(),
            timeout_seconds=self._config.timeout_seconds,
            verify=_tls_context(self._config.ca_bundle_path),
            transport=transport,
            sleep=sleep,
        )
        self._max_rows = settings.max_rows_per_file

    def available_entities(self) -> tuple[EntityType, ...]:
        return tuple(et for et in EntityType if et in self._config.entities)

    def fetch(self, entity_type: EntityType) -> Iterator[dict[str, Any]]:
        endpoint = self._config.entities.get(entity_type)
        if endpoint is None:
            raise SourceNotAvailableError("Diese Stammdatenart ist in der Konfiguration nicht enthalten.")
        paging = endpoint.pagination
        received = 0
        previous: list[Any] | None = None
        for index in range(MAX_PAGES):
            position = received if paging.mode == "offset" else paging.first_page + index
            payload = self._http.get_json(
                endpoint.path,
                {**endpoint.query, paging.position_param: position, paging.size_param: paging.page_size},
            )
            items = _items(payload, endpoint.items_path)
            # Only an empty page ends the loop: the server may deliver smaller pages than requested.
            if not items:
                return
            if items == previous:
                raise UpstreamError("Das Quellsystem beachtet die konfigurierten Seitenparameter nicht.")
            if previous is None:
                _check_fields(items, endpoint.fields)
            previous = items
            received += len(items)
            if received > self._max_rows:
                raise UpstreamError(
                    f"Das Quellsystem liefert mehr als {self._max_rows} Datensätze je Tabelle."
                )
            for item in items:
                yield _mapped(item, endpoint.fields)
        raise UpstreamError("Das Quellsystem liefert zu viele Seiten.")

    def close(self) -> None:
        self._http.close()


def _tls_context(ca_bundle_path: str | None) -> ssl.SSLContext:
    """Certificates are always verified; a private CA can be added but verification not switched off."""
    context = ssl.create_default_context()
    if ca_bundle_path:
        try:
            context.load_verify_locations(cafile=ca_bundle_path)
        except (OSError, ssl.SSLError) as exc:
            raise SourceNotAvailableError("Das CA-Zertifikat für S/4HANA ist nicht lesbar.") from exc
    return context


def _items(payload: Any, path: list[str]) -> list[Any]:
    for key in path:
        payload = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(payload, list) or not all(isinstance(i, dict) for i in payload):
        raise UpstreamError("Das Quellsystem hat eine andere Struktur geliefert als konfiguriert.")
    return payload


def _check_fields(items: list[Any], fields: dict[str, str]) -> None:
    """Interfaces may leave out empty fields of a record, but not a field in the whole first page."""
    missing = sorted(target for target, source in fields.items() if all(source not in i for i in items))
    if missing:
        raise UpstreamError(
            f"Das Quellsystem liefert konfigurierte Felder nicht. Bitte prüfen: {', '.join(missing)}."
        )


def _mapped(item: dict[str, Any], fields: dict[str, str]) -> dict[str, Any]:
    values = {target: item.get(source) for target, source in fields.items()}
    if any(isinstance(v, dict | list) for v in values.values()):
        raise UpstreamError("Ein konfiguriertes Feld enthält verschachtelte Werte.")
    return values
