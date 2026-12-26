"""Completeness: DQ-001, DQ-014, DQ-016, DQ-017."""

import re
from collections.abc import Collection, Iterator, Mapping
from typing import Annotated, Any

from pydantic import AfterValidator, Field, StringConstraints

from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, PartnerType, RuleCategory, Severity
from app.duplicate_detection.normalize import PLACEHOLDERS
from app.quality.rules.common import (
    E,
    RuleConfig,
    blank_field,
    blank_fields,
    config,
    key_of,
    known_fields,
    label,
    rule,
    title,
)
from app.quality.types import Finding, RuleContext
from app.schemas.profiles import ProfileConfig

PartnerFields = Annotated[list[str], AfterValidator(lambda v: known_fields(E.BUSINESS_PARTNER, v))]
DeviceFields = Annotated[list[str], AfterValidator(lambda v: known_fields(E.DEVICE, v))]


# --- DQ-001 ---------------------------------------------------------------------------------------


class PartnerIdentityConfig(RuleConfig):
    required_common: PartnerFields = Field(default=["partner_type"])
    required_person: PartnerFields = Field(default=["first_name", "last_name"])
    required_organization: PartnerFields = Field(default=["organization_name"])


def check_partner_identity(ctx: RuleContext) -> Iterator[Finding]:
    cfg = config(ctx, PartnerIdentityConfig)
    by_type = {
        PartnerType.PERSON: cfg.required_person,
        PartnerType.ORGANIZATION: cfg.required_organization,
    }
    for partner in ctx.view.all(E.BUSINESS_PARTNER):
        if is_blank(partner.get("partner_type")):
            # Without the type nobody can say which name fields are mandatory.
            yield blank_field(E.BUSINESS_PARTNER, partner, "partner_type")
            continue
        fields = dict.fromkeys([*cfg.required_common, *by_type.get(partner["partner_type"], [])])
        yield from blank_fields(E.BUSINESS_PARTNER, partner, fields)


# --- DQ-014 ---------------------------------------------------------------------------------------


class LocationAssignmentConfig(RuleConfig):
    require_melo_for_malo: bool = True
    require_malo_for_melo: bool = True


def check_location_assignments(ctx: RuleContext) -> Iterator[Finding]:
    cfg = config(ctx, LocationAssignmentConfig)
    if cfg.require_melo_for_malo:
        yield from _unassigned(ctx, E.MARKET_LOCATION, "malo_key", "Messlokation")
    if cfg.require_malo_for_melo:
        yield from _unassigned(ctx, E.METERING_LOCATION, "melo_key", "Marktlokation")


def _unassigned(ctx: RuleContext, entity_type: EntityType, field: str, partner: str) -> Iterator[Finding]:
    assigned = ctx.view.group_by(E.LOCATION_ASSIGNMENT, field)
    for record in ctx.view.all(entity_type):
        key = key_of(entity_type, record)
        if key not in assigned:
            yield Finding(
                entity_type=entity_type,
                entity_id=key,
                description=f"{title(entity_type, key)}: Es gibt keine Zuordnung zu einer {partner}.",
                evidence={"reason": "no_assignment"},
            )


def _examined_locations(cfg: Mapping[str, Any], _: ProfileConfig) -> Collection[EntityType]:
    parsed = LocationAssignmentConfig.model_validate(dict(cfg))
    wanted = ((E.MARKET_LOCATION, parsed.require_melo_for_malo),
              (E.METERING_LOCATION, parsed.require_malo_for_melo))  # fmt: skip
    return [entity_type for entity_type, active in wanted if active]


# --- DQ-016 ---------------------------------------------------------------------------------------

_ADDRESS_FIELDS = ("street", "house_number", "postal_code", "city")
_GERMAN_POSTAL_CODE = re.compile(r"[0-9]{5}")


class AddressConfig(RuleConfig):
    placeholders: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    ] = Field(default=list(PLACEHOLDERS), max_length=100)


def check_addresses(ctx: RuleContext) -> Iterator[Finding]:
    placeholders = {p.casefold() for p in config(ctx, AddressConfig).placeholders}
    for entity_type in (E.CONNECTION_OBJECT, E.BUSINESS_PARTNER):
        for record in ctx.view.all(entity_type):
            yield from blank_fields(entity_type, record, _ADDRESS_FIELDS)
            key = key_of(entity_type, record)
            for field in ("street", "city"):
                if str(record.get(field) or "").strip().casefold() in placeholders:
                    yield Finding(
                        entity_type=entity_type,
                        entity_id=key,
                        field=field,
                        description=f"{title(entity_type, key)}: Das Feld {label(entity_type, field)} "
                        "enthält einen Platzhalter statt einer Angabe.",
                        evidence={"reason": "placeholder"},
                    )
            country = str(record.get("country") or "").strip().upper()
            postal_code = record.get("postal_code")
            if (
                country in ("", "DE")
                and not is_blank(postal_code)
                and not _GERMAN_POSTAL_CODE.fullmatch(str(postal_code).strip())
            ):
                yield Finding(
                    entity_type=entity_type,
                    entity_id=key,
                    field="postal_code",
                    description=f"{title(entity_type, key)}: Die Postleitzahl einer deutschen Adresse muss "
                    "aus genau fünf Ziffern bestehen.",
                    evidence={"reason": "format", "length": len(str(postal_code).strip())},
                )


# --- DQ-017 ---------------------------------------------------------------------------------------


class DeviceFieldsConfig(RuleConfig):
    required_fields: DeviceFields = Field(
        default=["serial_number", "device_type", "manufacturer", "register_count"]
    )


def check_device_fields(ctx: RuleContext) -> Iterator[Finding]:
    fields = config(ctx, DeviceFieldsConfig).required_fields
    for device in ctx.view.all(E.DEVICE):
        yield from blank_fields(E.DEVICE, device, fields)


SPECS = (
    rule(
        "DQ-001",
        "Pflichtangaben zum Geschäftspartner",
        category=RuleCategory.COMPLETENESS,
        severity=Severity.HIGH,
        entity_types=[E.BUSINESS_PARTNER],
        description_de="Prüft, ob Partnertyp und die dazu passenden Namensfelder gefüllt sind: Vor- und "
        "Nachname bei Personen, Organisationsname bei Organisationen. Fehlt der Partnertyp, wird nur "
        "dieser gemeldet. Die Adresse prüft DQ-016.",
        guidance_de="Fehlende Angaben anhand von Vertragsunterlagen ergänzen, nicht schätzen.",
        check=check_partner_identity,
        config_model=PartnerIdentityConfig,
    ),
    rule(
        "DQ-014",
        "Zuordnung von Markt- und Messlokationen",
        category=RuleCategory.COMPLETENESS,
        severity=Severity.HIGH,
        entity_types=[E.MARKET_LOCATION, E.METERING_LOCATION],
        description_de="Meldet Marktlokationen ohne Messlokation und Messlokationen ohne Marktlokation. "
        "Mehrere Zuordnungen je Lokation sind zulässig, ein 1:1-Verhältnis wird nicht erwartet. "
        "Pauschalanlagen ohne Messung haben zu Recht keine Messlokation; dafür lässt sich jede Richtung "
        "einzeln abschalten.",
        guidance_de="Zuordnung mit Netzbetreiber oder Messstellenbetreiber klären und ergänzen. Bei "
        "Anlagen ohne Messung den Befund begründet ausnehmen.",
        check=check_location_assignments,
        config_model=LocationAssignmentConfig,
        examined=_examined_locations,
    ),
    rule(
        "DQ-016",
        "Vollständige Adressen",
        category=RuleCategory.COMPLETENESS,
        severity=Severity.MEDIUM,
        entity_types=[E.CONNECTION_OBJECT, E.BUSINESS_PARTNER],
        description_de="Prüft bei Anschlussobjekten und Geschäftspartnern Straße, Hausnummer, "
        "Postleitzahl und Ort: leere Felder, Platzhalter in Straße oder Ort sowie deutsche "
        "Postleitzahlen, die nicht aus fünf Ziffern bestehen. Ein leeres Land gilt als Deutschland.",
        guidance_de="Adresse mit einer verlässlichen Quelle abgleichen und vervollständigen.",
        check=check_addresses,
        config_model=AddressConfig,
    ),
    rule(
        "DQ-017",
        "Pflichtangaben zum Gerät",
        category=RuleCategory.COMPLETENESS,
        severity=Severity.MEDIUM,
        entity_types=[E.DEVICE],
        description_de="Prüft, ob Serialnummer, Gerätetyp, Hersteller und Anzahl der Zählwerke gefüllt "
        "sind. Die Liste der Felder ist konfigurierbar.",
        guidance_de="Angaben vom Typenschild oder aus den Lieferdaten des Geräts übernehmen.",
        check=check_device_fields,
        config_model=DeviceFieldsConfig,
    ),
)
