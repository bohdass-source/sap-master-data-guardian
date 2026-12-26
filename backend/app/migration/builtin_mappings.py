"""Demonstration mapping profile.

Target names are deliberately generic working titles. Real target objects and fields depend on
the target release and the chosen migration approach and must be filled in by the project.
"""

from typing import Any

from app.domain.catalog import CATALOG, Origin
from app.domain.enums import EntityType, MappingStatus

# Entity groups with a working title for the target; everything else starts unmapped.
_TARGET_TITLES: dict[EntityType, str] = {
    EntityType.BUSINESS_PARTNER: "Geschäftspartner (Zielobjekt im Projekt festlegen)",
    EntityType.CONTRACT_ACCOUNT: "Vertragskonto (Zielobjekt im Projekt festlegen)",
    EntityType.CONNECTION_OBJECT: "Anschlussobjekt (Zielobjekt im Projekt festlegen)",
    EntityType.PREMISE: "Verbrauchsstelle (Zielobjekt im Projekt festlegen)",
    EntityType.INSTALLATION: "Anlage (Zielobjekt im Projekt festlegen)",
    EntityType.CONTRACT: "Vertrag (Zielobjekt im Projekt festlegen)",
}


def _entry(entity_type: EntityType, field: str) -> dict[str, Any]:
    definition = CATALOG[entity_type]
    entry = {
        "entity_type": entity_type.value,
        "source_field": field,
        "target_object": "",
        "target_field": "",
        "transformation": "",
        "status": MappingStatus.UNMAPPED.value,
        "note": "",
    }
    if entity_type in _TARGET_TITLES:
        entry |= {
            "target_object": _TARGET_TITLES[entity_type],
            "target_field": definition.field(field).label_de,
            "transformation": "Wert unverändert übernehmen",
            "status": MappingStatus.MAPPED.value,
        }
    if definition.origin is not Origin.SAP_CONCEPT or field == "division":
        entry |= {
            "status": MappingStatus.REQUIRES_REVIEW.value,
            "note": "Abhängig von Customizing, Release und Marktrolle. Fachlich prüfen.",
        }
    return entry


BUILTIN_MAPPINGS: tuple[dict[str, Any], ...] = (
    {
        "code": "demo_utilities_mapping",
        "name_de": "Demo-Mapping Versorgungsstammdaten",
        "description_de": (
            "Vereinfachtes Beispielmapping der Anwendung. Es enthält keine SAP-Migrationsobjekte und keine "
            "Feldnamen eines Zielsystems. Beides ist im Projekt für Release und Migrationsansatz festzulegen."
        ),
        "entries": [_entry(et, name) for et, d in CATALOG.items() for name in d.field_names],
    },
)
