"""Field catalogue: the single description of every importable entity.

Import validation, column mapping, rules, exports, PII masking and the synthetic
generator all read this module. Field names are application-specific and simplified;
they are NOT names of SAP tables, fields or migration objects.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from app.domain.enums import Division, EntityType, MarketObjectType, PartnerType


class FieldType(StrEnum):
    STRING = "string"
    DATE = "date"
    INTEGER = "integer"
    ENUM = "enum"


class Origin(StrEnum):
    """Where the concept comes from (kept apart on purpose, see docs/sap-domain-model.md)."""

    SAP_CONCEPT = "sap_concept"
    MARKET_CONCEPT = "german_market_concept"
    APP_MAPPING = "application_mapping"


@dataclass(frozen=True, slots=True)
class FieldDef:
    name: str
    label_de: str
    type: FieldType = FieldType.STRING
    max_length: int = 120
    ref: EntityType | None = None
    enum_values: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    pii: bool = False


@dataclass(frozen=True, slots=True)
class EntityDef:
    type: EntityType
    label_de: str
    label_de_plural: str
    origin: Origin
    key: str
    fields: tuple[FieldDef, ...]

    def field(self, name: str) -> FieldDef:
        for item in self.fields:
            if item.name == name:
                return item
        raise KeyError(f"{self.type}.{name}")

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields)

    @property
    def references(self) -> Iterator[FieldDef]:
        return (f for f in self.fields if f.ref is not None)


_DIV = tuple(Division)


def _s(name: str, label: str, length: int = 120, *aliases: str, pii: bool = False) -> FieldDef:
    return FieldDef(name, label, max_length=length, aliases=aliases, pii=pii)


def _k(name: str, label: str, *aliases: str) -> FieldDef:
    return FieldDef(name, label, max_length=40, aliases=aliases)


def _r(name: str, label: str, ref: EntityType, *aliases: str) -> FieldDef:
    return FieldDef(name, label, max_length=40, ref=ref, aliases=aliases)


def _d(name: str, label: str, *aliases: str) -> FieldDef:
    return FieldDef(name, label, type=FieldType.DATE, aliases=aliases)


def _e(name: str, label: str, values: tuple[str, ...], *aliases: str) -> FieldDef:
    return FieldDef(name, label, type=FieldType.ENUM, max_length=20, enum_values=values, aliases=aliases)


_VALIDITY = (_d("valid_from", "Gültig ab", "gueltig_ab"), _d("valid_to", "Gültig bis", "gueltig_bis"))
_CHANGED = _d("changed_on", "Geändert am", "geaendert_am")
_SPARTE = _e("division", "Sparte", _DIV, "sparte")

_ADDRESS = (
    _s("street", "Straße", 120, "strasse", pii=True),
    _s("house_number", "Hausnummer", 20, "hausnummer", "hausnr", pii=True),
    _s("postal_code", "Postleitzahl", 20, "plz"),
    _s("city", "Ort", 80, "ort", "stadt"),
    _s("country", "Land", 2, "land"),
)

E_ = EntityType

CATALOG: dict[EntityType, EntityDef] = {
    d.type: d
    for d in (
        EntityDef(
            E_.BUSINESS_PARTNER,
            "Geschäftspartner",
            "Geschäftspartner",
            Origin.SAP_CONCEPT,
            "partner_number",
            (
                _k("partner_number", "GP-Nummer", "geschaeftspartner", "gp_nummer", "partner"),
                _e("partner_type", "Partnertyp", tuple(PartnerType), "partnertyp"),
                _s(
                    "organization_name", "Organisationsname", 160, "firma", "firmenname", "name_org", pii=True
                ),
                _s("first_name", "Vorname", 80, "vorname", pii=True),
                _s("last_name", "Nachname", 80, "nachname", pii=True),
                *_ADDRESS,
                _s("email", "E-Mail", 160, "e_mail", "mail", pii=True),
                _s("phone", "Telefon", 40, "telefon", pii=True),
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.CONTRACT_ACCOUNT,
            "Vertragskonto",
            "Vertragskonten",
            Origin.SAP_CONCEPT,
            "account_number",
            (
                _k("account_number", "Vertragskontonummer", "vertragskonto", "vk_nummer"),
                _r("partner_number", "GP-Nummer", E_.BUSINESS_PARTNER, "geschaeftspartner", "gp_nummer"),
                _s("account_category", "Vertragskontotyp", 20, "vertragskontotyp", "vk_typ"),
                _s("payment_terms", "Zahlungsbedingung", 20, "zahlungsbedingung"),
                _s("dunning_procedure", "Mahnverfahren", 20, "mahnverfahren"),
                _s("currency", "Währung", 3, "waehrung"),
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.CONNECTION_OBJECT,
            "Anschlussobjekt",
            "Anschlussobjekte",
            Origin.SAP_CONCEPT,
            "connection_object_number",
            (
                _k("connection_object_number", "Anschlussobjektnummer", "anschlussobjekt"),
                *_ADDRESS,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.PREMISE,
            "Verbrauchsstelle",
            "Verbrauchsstellen",
            Origin.SAP_CONCEPT,
            "premise_number",
            (
                _k("premise_number", "Verbrauchsstellennummer", "verbrauchsstelle"),
                _r(
                    "connection_object_number",
                    "Anschlussobjektnummer",
                    E_.CONNECTION_OBJECT,
                    "anschlussobjekt",
                ),
                _s("floor", "Stockwerk", 20, "stockwerk"),
                _s("location_note", "Lagehinweis", 120, "lagehinweis", "lage"),
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.INSTALLATION,
            "Anlage",
            "Anlagen",
            Origin.SAP_CONCEPT,
            "installation_number",
            (
                _k("installation_number", "Anlagennummer", "anlage"),
                _r("premise_number", "Verbrauchsstellennummer", E_.PREMISE, "verbrauchsstelle"),
                _SPARTE,
                _s("installation_type", "Anlagenart", 20, "anlagenart"),
                *_VALIDITY,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.CONTRACT,
            "Vertrag",
            "Verträge",
            Origin.SAP_CONCEPT,
            "contract_number",
            (
                _k("contract_number", "Vertragsnummer", "vertrag"),
                _r("account_number", "Vertragskontonummer", E_.CONTRACT_ACCOUNT, "vertragskonto"),
                _r("installation_number", "Anlagennummer", E_.INSTALLATION, "anlage"),
                _SPARTE,
                *_VALIDITY,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.DEVICE_LOCATION,
            "Geräteplatz",
            "Geräteplätze",
            Origin.SAP_CONCEPT,
            "device_location_number",
            (
                _k("device_location_number", "Geräteplatznummer", "geraeteplatz"),
                _r(
                    "connection_object_number",
                    "Anschlussobjektnummer",
                    E_.CONNECTION_OBJECT,
                    "anschlussobjekt",
                ),
                _s("location_note", "Lagehinweis", 120, "lagehinweis", "lage"),
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.DEVICE,
            "Gerät / Zähler",
            "Geräte / Zähler",
            Origin.SAP_CONCEPT,
            "device_number",
            (
                _k("device_number", "Gerätenummer", "geraet", "equipment"),
                _s("serial_number", "Serialnummer", 40, "serialnummer", "zaehlernummer"),
                _r("device_location_number", "Geräteplatznummer", E_.DEVICE_LOCATION, "geraeteplatz"),
                _r("installation_number", "Anlagennummer", E_.INSTALLATION, "anlage"),
                _SPARTE,
                _s("device_type", "Gerätetyp", 40, "geraetetyp"),
                _s("manufacturer", "Hersteller", 80, "hersteller"),
                FieldDef(
                    "register_count", "Anzahl Zählwerke", type=FieldType.INTEGER, aliases=("zaehlwerke",)
                ),
                *_VALIDITY,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.POINT_OF_DELIVERY,
            "Zählpunkt (SAP Point of Delivery)",
            "Zählpunkte (SAP Point of Delivery)",
            Origin.SAP_CONCEPT,
            "pod_key",
            (
                _k("pod_key", "Zählpunktschlüssel", "zaehlpunkt_key", "pod"),
                _s("external_id", "Zählpunktbezeichnung (extern)", 50, "zaehlpunktbezeichnung"),
                _r("installation_number", "Anlagennummer", E_.INSTALLATION, "anlage"),
                _SPARTE,
                *_VALIDITY,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.MARKET_LOCATION,
            "Marktlokation",
            "Marktlokationen",
            Origin.MARKET_CONCEPT,
            "malo_key",
            (
                _k("malo_key", "Marktlokation (interner Schlüssel)", "marktlokation_key"),
                _s("malo_id", "Marktlokations-ID", 50, "marktlokations_id", "maloid", "marktlokation"),
                _SPARTE,
                _s("network_operator_code", "Netzbetreiber (Codenummer)", 20, "netzbetreiber"),
                _s("supplier_code", "Lieferant (Codenummer)", 20, "lieferant"),
                *_VALIDITY,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.METERING_LOCATION,
            "Messlokation",
            "Messlokationen",
            Origin.MARKET_CONCEPT,
            "melo_key",
            (
                _k("melo_key", "Messlokation (interner Schlüssel)", "messlokation_key"),
                _s("melo_id", "Messlokations-ID", 50, "messlokations_id", "meloid", "messlokation"),
                _SPARTE,
                _s("metering_operator_code", "Messstellenbetreiber (Codenummer)", 20, "messstellenbetreiber"),
                *_VALIDITY,
                _CHANGED,
            ),
        ),
        EntityDef(
            E_.LOCATION_ASSIGNMENT,
            "MaLo/MeLo-Zuordnung",
            "MaLo/MeLo-Zuordnungen",
            Origin.MARKET_CONCEPT,
            "assignment_key",
            (
                _k("assignment_key", "Zuordnungsschlüssel", "zuordnung"),
                _r("malo_key", "Marktlokation (interner Schlüssel)", E_.MARKET_LOCATION, "marktlokation_key"),
                _r("melo_key", "Messlokation (interner Schlüssel)", E_.METERING_LOCATION, "messlokation_key"),
                *_VALIDITY,
            ),
        ),
        EntityDef(
            E_.POD_ASSIGNMENT,
            "Zählpunkt/Markt-Zuordnung",
            "Zählpunkt/Markt-Zuordnungen",
            Origin.APP_MAPPING,
            "assignment_key",
            (
                _k("assignment_key", "Zuordnungsschlüssel", "zuordnung"),
                _r("pod_key", "Zählpunktschlüssel", E_.POINT_OF_DELIVERY, "pod"),
                _e("market_object_type", "Marktobjekttyp", tuple(MarketObjectType), "marktobjekttyp"),
                # Points to malo_key or melo_key depending on market_object_type (rule DQ-019 resolves it).
                _k("market_object_key", "Marktobjekt (interner Schlüssel)", "marktobjekt"),
                *_VALIDITY,
            ),
        ),
    )
}


def entity_def(entity_type: EntityType) -> EntityDef:
    return CATALOG[entity_type]


def pii_fields(entity_type: EntityType) -> frozenset[str]:
    return frozenset(f.name for f in CATALOG[entity_type].fields if f.pii)
