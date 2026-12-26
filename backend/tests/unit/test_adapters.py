"""Data source adapters: files, generator, mock service over ASGI, configured S/4HANA source."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.core.config import Settings
from app.core.errors import UpstreamError
from app.demo.files import write_all
from app.demo.generator import generate_clean, generate_corrupted
from app.domain.enums import EntityType
from app.integrations.base import SAPDataSourceAdapter, SourceNotAvailableError
from app.integrations.factory import describe_sources, get_adapter
from app.integrations.local_files import LocalCSVAdapter, LocalJSONAdapter
from app.integrations.mock_sap.client import MockSAPAdapter, is_reachable
from app.integrations.mock_sap.server import app as mock_app
from app.integrations.read_only_http import ReadOnlyHttpClient
from app.integrations.s4hana import S4HANAAdapter
from app.integrations.synthetic import SyntheticAdapter
from pydantic import SecretStr

E = EntityType
SETTINGS = Settings(mock_sap_url="http://mock.test")
EXAMPLE = Path(__file__).resolve().parents[3] / "data/mapping_profiles/s4hana-adapter.example.json"


class AppTransport(httpx.BaseTransport):
    """Runs the real mock server in process and records the requests."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)

        async def call() -> httpx.Response:
            transport = httpx.ASGITransport(app=mock_app)
            async with httpx.AsyncClient(transport=transport) as client:
                return await client.request(request.method, request.url, headers=request.headers)

        response = asyncio.run(call())
        return httpx.Response(response.status_code, headers=response.headers, content=response.content)


class Script(httpx.BaseTransport):
    """Answers with prepared responses or errors, one after the other."""

    def __init__(self, *steps: httpx.Response | Exception) -> None:
        self.steps = list(steps)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


# --- interface and local sources ------------------------------------------------------------------


def test_adapters_offer_no_write_operation() -> None:
    public = {name for name in dir(SAPDataSourceAdapter) if not name.startswith("_")}
    assert public == {"available_entities", "close", "fetch"}
    assert {n for n in dir(ReadOnlyHttpClient) if not n.startswith("_")} == {"close", "get_json"}


def test_synthetic_adapter_delivers_the_generated_records() -> None:
    adapter = SyntheticAdapter(corrupted=False)
    assert list(adapter.fetch(E.CONTRACT)) == generate_clean()[E.CONTRACT]
    assert adapter.available_entities() == tuple(EntityType)


def test_local_csv_adapter(tmp_path: Path) -> None:
    write_all(tmp_path)
    adapter = LocalCSVAdapter(tmp_path / "synthetic/clean", SETTINGS)
    assert adapter.available_entities() == tuple(EntityType)
    rows = list(adapter.fetch(E.CONTRACT))
    assert len(rows) == 600
    assert rows[0]["contract_number"] == "0070000001"


def test_local_json_adapter_and_its_errors(tmp_path: Path) -> None:
    (tmp_path / "premises.json").write_text('[{"premise_number": "01"}]')
    (tmp_path / "contracts.json").write_text("broken")
    adapter = LocalJSONAdapter(tmp_path, SETTINGS)
    assert adapter.available_entities() == (E.PREMISE, E.CONTRACT)
    assert list(adapter.fetch(E.PREMISE)) == [{"premise_number": "01"}]
    with pytest.raises(SourceNotAvailableError):
        list(adapter.fetch(E.CONTRACT))
    with pytest.raises(SourceNotAvailableError):
        list(adapter.fetch(E.DEVICE))
    with pytest.raises(SourceNotAvailableError):
        LocalCSVAdapter(tmp_path / "missing", SETTINGS)


# --- mock source system ---------------------------------------------------------------------------


def test_mock_adapter_reads_all_pages_with_get_and_token() -> None:
    transport = AppTransport()
    with MockSAPAdapter(SETTINGS, page_size=250, transport=transport) as adapter:
        assert adapter.available_entities() == tuple(EntityType)
        rows = list(adapter.fetch(E.CONTRACT))
    expected = generate_corrupted()[0][E.CONTRACT]
    assert [r["contract_number"] for r in rows] == [r["contract_number"] for r in expected]
    assert [r.url.params.get("page") for r in transport.requests[1:]] == ["1", "2", "3"]
    assert {r.method for r in transport.requests} == {"GET"}
    assert all(r.headers["Authorization"] == "Bearer local-mock-token" for r in transport.requests)


def test_mock_server_rejects_wrong_tokens_without_retry() -> None:
    transport = AppTransport()
    settings = Settings(mock_sap_url="http://mock.test", mock_sap_token=SecretStr("wrong"))
    with (
        MockSAPAdapter(settings, transport=transport) as adapter,
        pytest.raises(UpstreamError, match="Anmeldung"),
    ):
        list(adapter.fetch(E.CONTRACT))
    assert len(transport.requests) == 1
    assert "wrong" not in repr(settings)


def test_mock_server_limits_and_health() -> None:
    transport = AppTransport()
    headers = {"Authorization": "Bearer local-mock-token"}
    with httpx.Client(transport=transport, base_url="http://mock.test", headers=headers) as client:
        assert client.get("/mock/master-data/contracts", params={"page_size": 501}).status_code == 422
        assert client.get("/mock/master-data/unknown").status_code == 422
        assert client.post("/mock/master-data/contracts").status_code == 405
        assert client.get("/mock/master-data/contracts", params={"page": 99}).json()["items"] == []
    assert is_reachable(SETTINGS, transport)
    assert not is_reachable(SETTINGS, Script(httpx.ConnectError("refused")))
    assert not is_reachable(SETTINGS, Script(httpx.Response(200, json={"service": "something else"})))


def test_mock_adapter_notices_missing_records() -> None:
    page = {"items": [{"a": "1"}], "has_more": False, "total": 5}
    with (
        MockSAPAdapter(SETTINGS, transport=Script(httpx.Response(200, json=page))) as adapter,
        pytest.raises(UpstreamError, match="nicht alle"),
    ):
        list(adapter.fetch(E.CONTRACT))


# --- retry behaviour ------------------------------------------------------------------------------


def http_client(script: Script, waits: list[float], **kwargs: Any) -> ReadOnlyHttpClient:
    return ReadOnlyHttpClient("http://x.test", "secret", transport=script, sleep=waits.append, **kwargs)


def test_retry_after_errors_and_rate_limits() -> None:
    waits: list[float] = []
    script = Script(
        httpx.Response(503),
        httpx.ConnectError("refused"),
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(200, json={"ok": True}),
    )
    assert http_client(script, waits).get_json("/a", {}) == {"ok": True}
    assert 0.5 <= waits[0] <= 0.75
    assert 1.0 <= waits[1] <= 1.25
    assert waits[2] == 7


def test_retry_after_as_date_and_upper_bound() -> None:
    waits: list[float] = []
    soon = format_datetime(datetime.now(UTC) + timedelta(seconds=10), usegmt=True)
    script = Script(
        httpx.Response(429, headers={"Retry-After": soon}),
        httpx.Response(429, headers={"Retry-After": "86400"}),
        httpx.Response(429, headers={"Retry-After": "nonsense"}),
        httpx.Response(200, json=[]),
    )
    http_client(script, waits).get_json("/a", {})
    assert 7 < waits[0] <= 10
    assert waits[1] == 30
    assert waits[2] < 3


def test_attempts_are_bounded() -> None:
    waits: list[float] = []
    script = Script(*[httpx.ReadTimeout("slow")] * 10)
    with pytest.raises(UpstreamError):
        http_client(script, waits).get_json("/a", {})
    assert len(script.requests) == 4
    assert len(waits) == 3


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(302, headers={"Location": "http://evil.test"}),
        httpx.Response(200, content=b"<html>"),
        httpx.Response(200, content=b"[" + b" " * 2000 + b"]"),
    ],
)
def test_unusable_answers_are_not_retried(response: httpx.Response) -> None:
    script = Script(response)
    with pytest.raises(UpstreamError):
        http_client(script, [], max_response_bytes=1000).get_json("/a", {})
    assert len(script.requests) == 1


# --- S/4HANA --------------------------------------------------------------------------------------


def s4_config(**changes: Any) -> dict[str, Any]:
    premises = {
        "path": "/customer/premises",
        "items_path": ["data", "rows"],
        "fields": {"premise_number": "NR", "floor": "ETAGE"},
        "query": {"lang": "de"},
        "pagination": {"mode": "offset", "position_param": "from", "size_param": "size", "page_size": 2},
    }
    return {"base_url": "https://erp.example/api", "entities": {"premises": premises}} | changes


@pytest.fixture
def s4_settings(tmp_path: Path) -> Callable[[Any], Settings]:
    def make(config: Any) -> Settings:
        path = tmp_path / "s4.json"
        path.write_text(config if isinstance(config, str) else json.dumps(config))
        return Settings(s4hana_config_path=str(path), s4hana_token=SecretStr("s4-token"))

    return make


def rows_page(*rows: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"data": {"rows": list(rows)}})


def test_s4hana_reads_as_configured(s4_settings: Callable[[Any], Settings]) -> None:
    script = Script(
        rows_page({"NR": "1", "ETAGE": "EG", "X": 1}, {"NR": "2"}),
        rows_page({"NR": "3", "ETAGE": None}),
        rows_page(),
    )
    with S4HANAAdapter(s4_settings(s4_config()), transport=script) as adapter:
        assert adapter.available_entities() == (E.PREMISE,)
        assert list(adapter.fetch(E.PREMISE)) == [
            {"premise_number": "1", "floor": "EG"},
            {"premise_number": "2", "floor": None},
            {"premise_number": "3", "floor": None},
        ]
        with pytest.raises(SourceNotAvailableError):
            list(adapter.fetch(E.DEVICE))
    assert [str(r.url) for r in script.requests] == [
        f"https://erp.example/api/customer/premises?lang=de&from={n}&size=2" for n in (0, 2, 3)
    ]
    assert {r.method for r in script.requests} == {"GET"}


def test_s4hana_page_numbers(s4_settings: Callable[[Any], Settings]) -> None:
    config = s4_config()
    config["entities"]["premises"]["pagination"] |= {"mode": "page", "first_page": 0}
    script = Script(rows_page({"NR": "1", "ETAGE": "1"}), rows_page())
    with S4HANAAdapter(s4_settings(config), transport=script) as adapter:
        list(adapter.fetch(E.PREMISE))
    assert [r.url.params["from"] for r in script.requests] == ["0", "1"]


@pytest.mark.parametrize(
    ("steps", "message"),
    [
        ([rows_page({"NR": "1", "ETAGE": "1"})] * 2, "Seitenparameter"),
        ([rows_page({"NR": "1"})], "floor"),
        ([rows_page({"NR": {"a": 1}, "ETAGE": "1"})], "verschachtelt"),
        ([httpx.Response(200, json={"rows": []})], "Struktur"),
    ],
)
def test_s4hana_answers_that_do_not_fit(
    s4_settings: Callable[[Any], Settings], steps: list[httpx.Response], message: str
) -> None:
    with (
        S4HANAAdapter(s4_settings(s4_config()), transport=Script(*steps)) as adapter,
        pytest.raises(UpstreamError, match=message),
    ):
        list(adapter.fetch(E.PREMISE))


def test_s4hana_is_reported_as_not_configured() -> None:
    settings = Settings(s4hana_config_path=None, mock_sap_url="http://127.0.0.1:9")
    with pytest.raises(SourceNotAvailableError, match="Nicht konfiguriert"):
        get_adapter("s4hana", settings)
    sources = {s.source: s for s in describe_sources(settings)}
    assert sources["synthetic_clean"].available
    assert sources["synthetic_corrupted"].reason is None
    assert not sources["s4hana"].available
    assert "Nicht konfiguriert" in (sources["s4hana"].reason or "")
    assert not sources["mock_sap"].available


def changed_endpoint(**changes: Any) -> dict[str, Any]:
    config = s4_config()
    config["entities"]["premises"] |= changes
    return config


@pytest.mark.parametrize(
    "config",
    [
        "no json",
        [],
        s4_config(base_url="http://erp.example"),
        s4_config(base_url="https://user:pw@erp.example"),
        s4_config(verify_tls=False),
        s4_config(entities={}),
        changed_endpoint(path="https://other.example/x"),
        changed_endpoint(path="//other.example/x"),
        changed_endpoint(path="/a/../b"),
        changed_endpoint(fields={"floor": "ETAGE"}),
        changed_endpoint(fields={"premise_number": "NR", "unknown": "X"}),
        changed_endpoint(fields={"premise_number": "<placeholder>"}),
    ],
)
def test_s4hana_rejects_unsafe_or_incomplete_configuration(
    s4_settings: Callable[[Any], Settings], config: Any
) -> None:
    with pytest.raises(SourceNotAvailableError):
        S4HANAAdapter(s4_settings(config))


def test_example_configuration_contains_placeholders_only() -> None:
    config = json.loads(EXAMPLE.read_text())
    assert "<" in config["base_url"]
    for endpoint in config["entities"].values():
        assert "<" in endpoint["path"]
        assert all(v.startswith("<") for v in endpoint["fields"].values())
    settings = Settings(s4hana_config_path=str(EXAMPLE), s4hana_token=SecretStr("x"))
    with pytest.raises(SourceNotAvailableError, match="base_url"):
        S4HANAAdapter(settings)
