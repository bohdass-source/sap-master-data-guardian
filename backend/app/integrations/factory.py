"""Creates adapters and describes the sources that the user can choose from."""

from typing import Literal

from app.core.config import Settings
from app.integrations.base import SAPDataSourceAdapter, SourceNotAvailableError
from app.integrations.mock_sap.client import MockSAPAdapter, is_reachable
from app.integrations.s4hana import S4HANAAdapter, load_config
from app.integrations.synthetic import SyntheticAdapter
from app.schemas.datasets import ImportSourceInfo

type SourceName = Literal["synthetic_clean", "synthetic_corrupted", "mock_sap", "s4hana"]


def get_adapter(source: SourceName, settings: Settings) -> SAPDataSourceAdapter:
    if source == "mock_sap":
        return MockSAPAdapter(settings)
    if source == "s4hana":
        return S4HANAAdapter(settings)
    return SyntheticAdapter(corrupted=source == "synthetic_corrupted")


def describe_sources(settings: Settings) -> list[ImportSourceInfo]:
    mock_available = is_reachable(settings)
    s4hana_problem: str | None = None
    try:
        load_config(settings)
    except SourceNotAvailableError as exc:
        s4hana_problem = exc.message_de
    return [
        ImportSourceInfo(
            source="synthetic_clean",
            label="Synthetische Daten, fehlerfrei",
            description="Fiktiver Bestand ohne eingebaute Fehler. Wird lokal erzeugt.",
            available=True,
        ),
        ImportSourceInfo(
            source="synthetic_corrupted",
            label="Synthetische Daten mit Fehlern",
            description="Gleicher fiktiver Bestand mit gezielt eingebauten Datenfehlern und Dubletten.",
            available=True,
        ),
        ImportSourceInfo(
            source="mock_sap",
            label="Simuliertes Quellsystem",
            description="Lokaler Testdienst mit fiktiven Daten. Er bildet keine SAP-Schnittstelle nach.",
            available=mock_available,
            reason=None if mock_available else "Der lokale Testdienst ist nicht erreichbar.",
        ),
        ImportSourceInfo(
            source="s4hana",
            label="S/4HANA über eigene Konfiguration",
            description="Nur lesender Abruf über kundenspezifisch konfigurierte Schnittstellen. "
            "Nicht gegen ein SAP-System getestet.",
            available=s4hana_problem is None,
            reason=s4hana_problem,
        ),
    ]
