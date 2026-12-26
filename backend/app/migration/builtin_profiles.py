"""Built-in migration profiles.

Requirements, limits and weights are demonstration values of this application. They are not an
official SAP checklist and have to be adapted in a real project.
"""

from app.domain.enums import EntityType, Severity
from app.schemas.profiles import ProfileConfig, ProfileCreate, RuleThreshold, ScoreWeights

E = EntityType

DEFAULT_PROFILE_CODE = "selected_master_data_transfer"

_CORE_FIELDS: dict[EntityType, list[str]] = {
    E.BUSINESS_PARTNER: ["partner_type", "street", "house_number", "postal_code", "city", "country"],
    E.CONTRACT_ACCOUNT: ["partner_number", "account_category", "payment_terms", "currency"],
    E.CONNECTION_OBJECT: ["street", "house_number", "postal_code", "city", "country"],
    E.PREMISE: ["connection_object_number"],
    E.INSTALLATION: ["premise_number", "division", "valid_from"],
    E.CONTRACT: ["account_number", "installation_number", "division", "valid_from"],
    E.DEVICE_LOCATION: ["connection_object_number"],
    E.DEVICE: ["serial_number", "device_type", "manufacturer", "register_count", "division"],
    E.POINT_OF_DELIVERY: ["installation_number", "division"],
    E.MARKET_LOCATION: ["malo_id", "division", "network_operator_code"],
    E.METERING_LOCATION: ["melo_id", "division", "metering_operator_code"],
}

# The complete conversion also needs what is kept for history and dunning.
_EXTENDED_FIELDS = _CORE_FIELDS | {
    E.CONTRACT_ACCOUNT: [*_CORE_FIELDS[E.CONTRACT_ACCOUNT], "dunning_procedure"],
    E.INSTALLATION: [*_CORE_FIELDS[E.INSTALLATION], "installation_type"],
    E.DEVICE: [
        *_CORE_FIELDS[E.DEVICE],
        "device_location_number",
        "installation_number",
        "valid_from",
    ],
    E.POINT_OF_DELIVERY: [*_CORE_FIELDS[E.POINT_OF_DELIVERY], "external_id"],
    E.MARKET_LOCATION: [*_CORE_FIELDS[E.MARKET_LOCATION], "supplier_code"],
}

BUILTIN_PROFILES: tuple[ProfileCreate, ...] = (
    ProfileCreate(
        code="data_quality_assessment",
        name_de="Bestandsaufnahme Datenqualität",
        description_de="Erste Einschätzung eines Bestands ohne Migrationsentscheidung. Auch Teilbestände "
        "sind erlaubt. Nur kritische Befunde blockieren, eine Mindestpunktzahl gibt es nicht.",
        configuration=ProfileConfig(
            required_fields=_CORE_FIELDS,
            blocking_severities=[Severity.CRITICAL],
            warning_rules=["DQ-002"],
        ),
    ),
    ProfileCreate(
        code=DEFAULT_PROFILE_CODE,
        name_de="Selektive Stammdatenübernahme",
        description_de="Übernahme ausgewählter Stammdaten in ein neues System. Alle 13 Datengruppen "
        "werden erwartet. Kritische Befunde sowie fehlerhafte oder doppelte Marktlokations-IDs blockieren, "
        "mögliche Dubletten sind Hinweise.",
        configuration=ProfileConfig(
            required_entities=list(EntityType),
            required_fields=_CORE_FIELDS,
            blocking_severities=[Severity.CRITICAL],
            blocking_rules=["DQ-012", "DQ-013"],
            warning_rules=["DQ-002"],
            max_reference_violation_percent=1,
            minimum_score=95,
        ),
    ),
    ProfileCreate(
        code="transformation_preparation",
        name_de="Vorbereitung einer Systemumstellung",
        description_de="Strengere Prüfung für die Umstellung eines Gesamtbestands: zusätzliche "
        "Pflichtfelder, überlappende Verträge und Spartenkonflikte blockieren, Datensätze sollen in den "
        "letzten fünf Jahren geändert oder bestätigt worden sein.",
        configuration=ProfileConfig(
            required_entities=list(EntityType),
            required_fields=_EXTENDED_FIELDS,
            blocking_severities=[Severity.CRITICAL],
            blocking_rules=["DQ-006", "DQ-007", "DQ-012", "DQ-013", "DQ-015"],
            warning_rules=["DQ-021"],
            rule_thresholds={"DQ-002": RuleThreshold(max_percent=2)},
            max_reference_violation_percent=0.5,
            max_record_age_days=1826,
            minimum_score=97,
            weights=ScoreWeights(
                completeness=25, validity=20, referential_integrity=30, uniqueness=10, other=15
            ),
        ),
    ),
    ProfileCreate(
        code="custom_scope",
        name_de="Eigener Umfang (Vorlage)",
        description_de="Vorlage für einen eigenen Migrationsumfang. Enthalten sind nur Geschäftspartner, "
        "Vertragskonten und Verträge; Umfang, Pflichtfelder und Grenzen bitte anpassen.",
        configuration=ProfileConfig(
            required_entities=[E.BUSINESS_PARTNER, E.CONTRACT_ACCOUNT, E.CONTRACT],
            required_fields={
                et: _CORE_FIELDS[et] for et in (E.BUSINESS_PARTNER, E.CONTRACT_ACCOUNT, E.CONTRACT)
            },
            blocking_severities=[Severity.CRITICAL],
            warning_rules=["DQ-002"],
            minimum_score=90,
        ),
    ),
)
