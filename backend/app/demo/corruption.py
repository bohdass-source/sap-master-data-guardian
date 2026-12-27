"""Injects designed defects into the clean baseline and derives the expected findings.

This module is the independent oracle for the rules engine: the expected findings follow from
the injection itself and from the written rule semantics. It must never import
`app.quality`. Every defect works on its own supply chain, so defects cannot interfere.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from app.demo.clean import Baseline, Chain, Numbers, Row, Trait
from app.domain.catalog import CATALOG, pii_fields
from app.domain.enums import Division, EntityType, MarketObjectType, PartnerType

E = EntityType
DAY = timedelta(days=1)

# chain attribute -> entity type, for the generic helpers
_ENTITY_OF = {
    "partner": E.BUSINESS_PARTNER,
    "account": E.CONTRACT_ACCOUNT,
    "contract": E.CONTRACT,
    "predecessor": E.CONTRACT,
    "connection_object": E.CONNECTION_OBJECT,
    "premise": E.PREMISE,
    "installation": E.INSTALLATION,
    "device_location": E.DEVICE_LOCATION,
    "device": E.DEVICE,
    "pod": E.POINT_OF_DELIVERY,
    "malo": E.MARKET_LOCATION,
    "melo": E.METERING_LOCATION,
    "location_assignment": E.LOCATION_ASSIGNMENT,
    "pod_assignment": E.POD_ASSIGNMENT,
}


def key_of(entity_type: EntityType, row: Row) -> str:
    return str(row[CATALOG[entity_type].key])


def other_division(division: str) -> str:
    return Division.GAS.value if division == Division.STROM else Division.STROM.value


@dataclass
class Injector:
    base: Baseline
    defects: list[dict[str, Any]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    pairs: list[dict[str, Any]] = field(default_factory=list)
    controls: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._pools: dict[Trait, list[Chain]] = defaultdict(list)
        for chain in self.base.chains:
            self._pools[chain.trait].append(chain)
        self._missing = 0
        self._next = {et: len(rows) + 1 for et, rows in self.base.records.items()}

    # --- choosing and changing records -------------------------------------------------

    def take(self, trait: Trait = Trait.PLAIN, where: Callable[[Chain], bool] | None = None) -> Chain:
        """Reserve a chain nobody else uses."""
        pool = self._pools[trait]
        for position, chain in enumerate(pool):
            if where is None or where(chain):
                return pool.pop(position)
        raise RuntimeError(f"no matching chain left for {trait}")

    def defect(
        self,
        kind: str,
        description: str,
        entity_type: EntityType,
        entity_id: str,
        name: str | None,
        change: Row,
    ) -> str:
        defect_id = f"DEF-{len(self.defects) + 1:03d}"
        self.defects.append(
            {
                "defect_id": defect_id,
                "kind": kind,
                "description_de": description,
                "entity_type": entity_type.value,
                "entity_id": entity_id,
                "field": name,
                "change": change,
            }
        )
        return defect_id

    def set(self, chain: Chain, part: str, name: str, value: Any, kind: str, description: str) -> str:
        """Change one field of one record and register the change as a defect."""
        entity_type = _ENTITY_OF[part]
        row = getattr(chain, part)
        row[name] = value
        blank = value is None or not str(value).strip()
        change: Row = {"action": "blank" if blank else "set"}
        if not blank and name not in pii_fields(entity_type):
            change["value"] = value.isoformat() if isinstance(value, date) else value
        return self.defect(kind, description, entity_type, key_of(entity_type, row), name, change)

    def add(self, entity_type: EntityType, template: Row | None = None, **values: Any) -> Row:
        definition = CATALOG[entity_type]
        number = self._next[entity_type]
        self._next[entity_type] += 1
        row: Row = dict.fromkeys(definition.field_names)
        row |= (template or {}) | values | {definition.key: Numbers.key(entity_type, number)}
        self.base.records[entity_type].append(row)
        return row

    def remove(self, entity_type: EntityType, row: Row) -> None:
        rows = self.base.records[entity_type]
        rows[:] = [r for r in rows if r is not row]

    def missing_key(self, entity_type: EntityType) -> str:
        """A syntactically plausible key that no record has."""
        self._missing += 1
        return Numbers.key(entity_type, 9_990_000 + self._missing)

    # --- expected results ---------------------------------------------------------------

    def expect(
        self,
        rule: str,
        entity_type: EntityType,
        row: Row,
        name: str | None,
        defect: str,
        discriminator: str | None = None,
    ) -> None:
        finding: Row = {
            "rule_code": rule,
            "entity_type": entity_type.value,
            "entity_id": key_of(entity_type, row),
            "field": name,
        }
        if discriminator is not None:
            finding["discriminator"] = discriminator
        self.findings.append(finding | {"caused_by": defect})

    def expect_part(
        self,
        rule: str,
        chain: Chain,
        part: str,
        name: str | None,
        defect: str,
        discriminator: str | None = None,
    ) -> None:
        self.expect(rule, _ENTITY_OF[part], getattr(chain, part), name, defect, discriminator)

    def control(self, rule: str, kind: str, description: str, entity_type: EntityType, *rows: Row) -> None:
        """An unusual but correct situation that must NOT produce a finding."""
        self.controls.append(
            {
                "rule_code": rule,
                "kind": kind,
                "description_de": description,
                "entity_type": entity_type.value,
                "entity_ids": [key_of(entity_type, r) for r in rows],
            }
        )


# --- completeness and addresses -----------------------------------------------------------


def _identity_gaps(inj: Injector) -> None:
    def is_person(chain: Chain) -> bool:
        return bool(chain.partner["partner_type"] == PartnerType.PERSON)

    cases: list[tuple[str, Any, Callable[[Chain], bool], str]] = [
        ("last_name", None, is_person, "Nachname fehlt"),
        ("last_name", None, is_person, "Nachname fehlt"),
        ("last_name", "   ", is_person, "Nachname besteht nur aus Leerzeichen"),
        ("first_name", None, is_person, "Vorname fehlt"),
        ("first_name", None, is_person, "Vorname fehlt"),
        ("organization_name", None, lambda c: not is_person(c), "Organisationsname fehlt"),
        ("organization_name", None, lambda c: not is_person(c), "Organisationsname fehlt"),
        ("partner_type", None, is_person, "Partnertyp fehlt"),
        ("partner_type", None, lambda c: not is_person(c), "Partnertyp fehlt"),
    ]
    for name, value, where, description in cases:
        chain = inj.take(where=where)
        defect = inj.set(chain, "partner", name, value, "missing_identity_field", description)
        inj.expect_part("DQ-001", chain, "partner", name, defect)


def _address_defects(inj: Injector) -> None:
    cases: list[tuple[str, Any, str, str]] = [
        ("street", None, "missing_address_field", "Straße fehlt"),
        ("house_number", None, "missing_address_field", "Hausnummer fehlt"),
        ("postal_code", None, "missing_address_field", "Postleitzahl fehlt"),
        ("city", None, "missing_address_field", "Ort fehlt"),
        ("postal_code", "123", "invalid_postal_code", "Führende Nullen der Postleitzahl verloren"),
        ("postal_code", "0O1O1", "invalid_postal_code", "Postleitzahl enthält Buchstaben"),
        ("street", "Unbekannt", "address_placeholder", "Platzhalter statt Straße"),
        ("city", "xxx", "address_placeholder", "Platzhalter statt Ort"),
    ]
    for part in ("connection_object", "partner"):
        for name, value, kind, description in cases:
            chain = inj.take()
            defect = inj.set(chain, part, name, value, kind, description)
            inj.expect_part("DQ-016", chain, part, name, defect)

    chain = inj.take()
    chain.partner.update(country="NL", postal_code="1234 AB", city="Fiktivdam")
    inj.control(
        "DQ-016",
        "foreign_postal_code",
        "Ausländische Anschrift: Das deutsche PLZ-Format gilt nicht.",
        E.BUSINESS_PARTNER,
        chain.partner,
    )


def _device_gaps(inj: Injector) -> None:
    labels = {
        "serial_number": "Serialnummer fehlt",
        "device_type": "Gerätetyp fehlt",
        "manufacturer": "Hersteller fehlt",
        "register_count": "Anzahl der Zählwerke fehlt",
    }
    for name, description in labels.items():
        for _ in range(2):
            chain = inj.take()
            defect = inj.set(chain, "device", name, None, "missing_device_field", description)
            inj.expect_part("DQ-017", chain, "device", name, defect)
    chain = inj.take()  # two gaps on one device are two findings
    for name in ("device_type", "manufacturer"):
        defect = inj.set(chain, "device", name, None, "missing_device_field", labels[name])
        inj.expect_part("DQ-017", chain, "device", name, defect)


def _profile_gaps(inj: Injector) -> None:
    """Fields that only the migration profile requires (DQ-020)."""
    cases = (
        ("account", "account_category", 2),
        ("account", "payment_terms", 2),
        ("account", "currency", 1),
        ("installation", "division", 1),
        ("installation", "valid_from", 1),
        ("contract", "division", 1),
        ("device", "division", 1),
        ("pod", "division", 1),
        ("malo", "division", 1),
        ("malo", "network_operator_code", 2),
        ("melo", "melo_id", 2),
        ("melo", "division", 1),
        ("melo", "metering_operator_code", 2),
    )
    for part, name, count in cases:
        label = CATALOG[_ENTITY_OF[part]].field(name).label_de
        for _ in range(count):
            chain = inj.take()
            defect = inj.set(chain, part, name, None, "missing_profile_field", f"Pflichtfeld fehlt: {label}")
            inj.expect_part("DQ-020", chain, part, name, defect)


# --- references ---------------------------------------------------------------------------


def _break_reference(
    inj: Injector, chain: Chain, part: str, name: str, target: EntityType, blank: bool
) -> str:
    if blank:
        return inj.set(chain, part, name, None, "missing_reference", f"Verweis auf {_label(target)} fehlt")
    value = inj.missing_key(target)
    description = f"Verweis auf nicht vorhandenen Schlüssel ({_label(target)})"
    return inj.set(chain, part, name, value, "broken_reference", description)


def _label(entity_type: EntityType) -> str:
    return CATALOG[entity_type].label_de


def _core_references(inj: Injector) -> None:
    """DQ-003, 004, 005, 008, 009, 010: four unknown keys and two blank ones each."""
    pattern = (False, False, False, False, True, True)

    for blank in pattern:
        chain = inj.take()
        defect = _break_reference(inj, chain, "account", "partner_number", E.BUSINESS_PARTNER, blank)
        inj.expect_part("DQ-003", chain, "account", "partner_number", defect)
        # The partner loses its only contract account.
        inj.expect_part("DQ-019", chain, "partner", None, defect)
    for blank in (False, True):
        chain = inj.take(Trait.SECOND_ACCOUNT)  # the partner keeps another account: no second finding
        defect = _break_reference(inj, chain, "account", "partner_number", E.BUSINESS_PARTNER, blank)
        inj.expect_part("DQ-003", chain, "account", "partner_number", defect)

    for blank in pattern:
        chain = inj.take()
        defect = _break_reference(inj, chain, "contract", "account_number", E.CONTRACT_ACCOUNT, blank)
        inj.expect_part("DQ-004", chain, "contract", "account_number", defect)
        inj.expect_part("DQ-019", chain, "account", None, defect)
    chain = inj.take(Trait.PREDECESSOR_SAME_ACCOUNT)  # the ended contract still uses the account
    defect = _break_reference(inj, chain, "contract", "account_number", E.CONTRACT_ACCOUNT, False)
    inj.expect_part("DQ-004", chain, "contract", "account_number", defect)

    for blank in pattern:
        chain = inj.take()
        defect = _break_reference(inj, chain, "contract", "installation_number", E.INSTALLATION, blank)
        inj.expect_part("DQ-005", chain, "contract", "installation_number", defect)

    for rule, part in (("DQ-008", "device_location"), ("DQ-009", "premise")):
        for blank in pattern:
            chain = inj.take()  # the connection object stays in use through the other child
            defect = _break_reference(
                inj, chain, part, "connection_object_number", E.CONNECTION_OBJECT, blank
            )
            inj.expect_part(rule, chain, part, "connection_object_number", defect)

    for blank in pattern:
        chain = inj.take()
        defect = _break_reference(inj, chain, "installation", "premise_number", E.PREMISE, blank)
        inj.expect_part("DQ-010", chain, "installation", "premise_number", defect)
        inj.expect_part("DQ-019", chain, "premise", None, defect)
    chain = inj.take(Trait.SECOND_METERING)  # the metering-only installation still uses the premise
    defect = _break_reference(inj, chain, "installation", "premise_number", E.PREMISE, False)
    inj.expect_part("DQ-010", chain, "installation", "premise_number", defect)


def _secondary_references(inj: Injector) -> None:
    """DQ-019 (a) with the knock-on findings on the records that are no longer referenced."""
    for part, name, target in (
        ("device", "device_location_number", E.DEVICE_LOCATION),
        ("device", "installation_number", E.INSTALLATION),
        ("pod", "installation_number", E.INSTALLATION),
        ("location_assignment", "malo_key", E.MARKET_LOCATION),
        ("location_assignment", "melo_key", E.METERING_LOCATION),
        ("pod_assignment", "pod_key", E.POINT_OF_DELIVERY),
        ("pod_assignment", "market_object_key", E.MARKET_LOCATION),
    ):
        for blank in (False, True):
            chain = inj.take()
            defect = _break_reference(inj, chain, part, name, target, blank)
            inj.expect_part("DQ-019", chain, part, name, defect)
            if name == "malo_key":
                inj.expect_part("DQ-014", chain, "malo", None, defect)
            elif name == "melo_key":
                inj.expect_part("DQ-014", chain, "melo", None, defect)
            elif name == "pod_key":
                inj.expect_part("DQ-019", chain, "pod", None, defect)

    chain = inj.take()  # the key exists, but only as a market location
    defect = inj.set(
        chain,
        "pod_assignment",
        "market_object_type",
        MarketObjectType.MELO.value,
        "wrong_market_object_type",
        "Marktobjekttyp passt nicht zum Schlüssel des Marktobjekts",
    )
    inj.expect_part("DQ-019", chain, "pod_assignment", "market_object_key", defect)


def _isolated_records(inj: Injector) -> None:
    """DQ-019 (b): records nobody uses."""

    def isolated(entity_type: EntityType, row: Row, description: str) -> None:
        defect = inj.defect(
            "isolated_record",
            description,
            entity_type,
            key_of(entity_type, row),
            None,
            {"action": "add_record"},
        )
        inj.expect("DQ-019", entity_type, row, None, defect)

    for partner in inj.base.spare_partners:
        row = inj.add(E.BUSINESS_PARTNER, partner)
        isolated(E.BUSINESS_PARTNER, row, "Zusätzlicher Geschäftspartner ohne Vertragskonto")
    for _ in range(3):
        row = inj.add(E.CONTRACT_ACCOUNT, inj.take().account)
        isolated(E.CONTRACT_ACCOUNT, row, "Zusätzliches Vertragskonto ohne Vertrag")
    for address in inj.base.spare_addresses[:3]:
        row = inj.add(E.CONNECTION_OBJECT, address, changed_on=date(2024, 3, 1))
        isolated(
            E.CONNECTION_OBJECT, row, "Zusätzliches Anschlussobjekt ohne Verbrauchsstelle und Geräteplatz"
        )
    for _ in range(3):
        row = inj.add(E.PREMISE, inj.take().premise)
        isolated(E.PREMISE, row, "Zusätzliche Verbrauchsstelle ohne Anlage")
    for _ in range(3):
        chain = inj.take()
        inj.remove(E.POD_ASSIGNMENT, chain.pod_assignment)
        defect = inj.defect(
            "missing_pod_assignment",
            "Zuordnung des Zählpunkts zum Marktobjekt entfernt",
            E.POD_ASSIGNMENT,
            chain.pod_assignment["assignment_key"],
            None,
            {"action": "remove_record"},
        )
        inj.expect_part("DQ-019", chain, "pod", None, defect)


# --- contracts and validity ---------------------------------------------------------------


def _contract_dates(inj: Injector) -> None:
    for _ in range(3):
        chain = inj.take()
        defect = inj.set(
            chain, "contract", "valid_from", None, "missing_contract_start", "Vertragsbeginn fehlt"
        )
        inj.expect_part("DQ-006", chain, "contract", "valid_from", defect)
    for days in (1, 30, 200, 365):
        chain = inj.take()
        until = chain.contract["valid_from"] - timedelta(days=days)
        defect = inj.set(
            chain,
            "contract",
            "valid_to",
            until,
            "inverted_contract_dates",
            "Vertragsende liegt vor dem Beginn",
        )
        inj.expect_part("DQ-006", chain, "contract", "valid_to", defect)


def _contract_overlaps(inj: Injector) -> None:
    same, other = Trait.PREDECESSOR_SAME_ACCOUNT, Trait.PREDECESSOR_OTHER_ACCOUNT
    cases: tuple[tuple[Trait, int | None, str, str], ...] = (
        (same, 45, "contract_overlap", "Vorgängervertrag endet 45 Tage nach Beginn des Folgevertrags"),
        (other, 14, "contract_overlap", "Vorgängervertrag endet 14 Tage nach Beginn des Folgevertrags"),
        (other, 90, "contract_overlap", "Vorgängervertrag endet 90 Tage nach Beginn des Folgevertrags"),
        (same, 0, "contract_same_day_change", "Vorgängervertrag endet am Tag des Folgevertragsbeginns"),
        (other, 0, "contract_same_day_change", "Vorgängervertrag endet am Tag des Folgevertragsbeginns"),
        (same, None, "contract_not_ended", "Vorgängervertrag wurde nicht beendet"),
        (other, None, "contract_not_ended", "Vorgängervertrag wurde nicht beendet"),
    )
    for trait, days, kind, description in cases:
        chain = inj.take(trait)
        if chain.predecessor is None:
            raise RuntimeError("chain without predecessor")
        until = None if days is None else chain.contract["valid_from"] + timedelta(days=days)
        defect = inj.set(chain, "predecessor", "valid_to", until, kind, description)
        inj.expect_part(
            "DQ-007", chain, "contract", "valid_from", defect, chain.predecessor["contract_number"]
        )

    chain = inj.take()  # same start date: the larger key gets the finding
    twin = inj.add(E.CONTRACT, chain.contract)
    defect = inj.defect(
        "contract_entered_twice",
        "Vertrag mit gleichem Beginn für dieselbe Anlage doppelt angelegt",
        E.CONTRACT,
        twin["contract_number"],
        None,
        {"action": "add_record"},
    )
    inj.expect("DQ-007", E.CONTRACT, twin, "valid_from", defect, chain.contract["contract_number"])


def _inverted_ranges(inj: Injector) -> None:
    """DQ-018 (a). A record with an invalid range is not compared with its parent as well."""
    for part in ("installation", "device", "pod", "malo", "melo", "location_assignment", "pod_assignment"):
        chain = inj.take()
        until = getattr(chain, part)["valid_from"] - timedelta(days=10)
        defect = inj.set(
            chain, part, "valid_to", until, "inverted_validity", "Gültigkeitsende liegt vor dem Beginn"
        )
        inj.expect_part("DQ-018", chain, part, "valid_to", defect)


def _outside_parent(inj: Injector) -> None:
    """DQ-018 (b)."""
    for days in (1, 60, 400):
        chain = inj.take()
        start = chain.installation["valid_from"] - timedelta(days=days)
        defect = inj.set(
            chain,
            "contract",
            "valid_from",
            start,
            "outside_parent_validity",
            "Vertrag beginnt vor der Anlage",
        )
        inj.expect_part("DQ-018", chain, "contract", "valid_from", defect, E.INSTALLATION.value)
    for days in (1, 180):
        chain = inj.take(Trait.PLANNED_END)
        until = chain.installation["valid_to"] + timedelta(days=days)
        defect = inj.set(
            chain, "contract", "valid_to", until, "outside_parent_validity", "Vertrag endet nach der Anlage"
        )
        inj.expect_part("DQ-018", chain, "contract", "valid_to", defect, E.INSTALLATION.value)

    # Both boundaries are violated: one finding, on the first violated boundary.
    chain = inj.take(Trait.PLANNED_END)
    chain.contract["valid_to"] = chain.installation["valid_to"] + timedelta(days=30)
    defect = inj.set(
        chain,
        "contract",
        "valid_from",
        chain.installation["valid_from"] - timedelta(days=30),
        "outside_parent_validity",
        "Vertrag beginnt vor und endet nach der Anlage",
    )
    inj.expect_part("DQ-018", chain, "contract", "valid_from", defect, E.INSTALLATION.value)

    for part, parent in (("malo", E.MARKET_LOCATION), ("melo", E.METERING_LOCATION)):
        for _ in range(2):
            chain = inj.take()
            start = getattr(chain, part)["valid_from"] + timedelta(days=90)
            description = "Zuordnung beginnt vor der Gültigkeit der Lokation"
            defect = inj.set(chain, part, "valid_from", start, "outside_parent_validity", description)
            inj.expect_part("DQ-018", chain, "location_assignment", "valid_from", defect, parent.value)

    chain = inj.take(Trait.PLANNED_END)  # the MeLo has no end, only the MaLo is exceeded
    until = chain.malo["valid_to"] + timedelta(days=60)
    description = "Zuordnung endet nach der Marktlokation"
    defect = inj.set(chain, "location_assignment", "valid_to", until, "outside_parent_validity", description)
    inj.expect_part("DQ-018", chain, "location_assignment", "valid_to", defect, E.MARKET_LOCATION.value)


# --- devices and market objects -----------------------------------------------------------


def _same_division(chain: Chain) -> Callable[[Chain], bool]:
    return lambda other: other.division == chain.division


def _device_conflicts(inj: Injector) -> None:
    for size in (2, 2, 2, 2, 3):
        first = inj.take()
        group = [first, *(inj.take(where=_same_division(first)) for _ in range(size - 1))]
        group.sort(key=lambda c: str(c.device["device_number"]))
        original = group[0].device
        for chain in group[1:]:
            chain.device["device_type"] = original["device_type"]
            defect = inj.set(
                chain,
                "device",
                "serial_number",
                original["serial_number"],
                "duplicate_serial_number",
                "Serialnummer und Gerätetyp bereits bei einem anderen Gerät vergeben",
            )
            inj.expect_part("DQ-011", chain, "device", "serial_number", defect)

    for _ in range(6):
        chain, foreign = inj.take(), inj.take(Trait.SECOND_METERING)
        defect = inj.set(
            chain,
            "device",
            "device_location_number",
            foreign.device_location["device_location_number"],
            "device_at_wrong_site",
            "Geräteplatz gehört zu einem anderen Anschlussobjekt als die Anlage",
        )
        inj.expect_part("DQ-011", chain, "device", "device_location_number", defect)

    old = inj.take()
    new = inj.take(where=_same_division(old))
    old.device["valid_to"] = max(old.device["valid_from"], new.device["valid_from"] - DAY) + DAY * 100
    new.device.update(
        serial_number=old.device["serial_number"],
        device_type=old.device["device_type"],
        valid_from=old.device["valid_to"] + DAY,
    )
    inj.control(
        "DQ-011",
        "device_reused",
        "Gerät nach dem Ausbau erneut eingebaut: gleiche Serialnummer ohne zeitliche Überschneidung.",
        E.DEVICE,
        old.device,
        new.device,
    )


def _malo_ids(inj: Injector) -> None:
    def cut(value: str) -> str:
        return value[:10]

    def wrong_check_digit(value: str) -> str:
        return f"{value[:10]}{(int(value[10]) + 1) % 10}"

    cases: tuple[tuple[Callable[[str], str | None], str], ...] = (
        (lambda v: None, "Marktlokations-ID fehlt"),
        (cut, "Marktlokations-ID hat nur 10 Stellen"),
        (wrong_check_digit, "Marktlokations-ID hat eine falsche Prüfziffer"),
        (wrong_check_digit, "Marktlokations-ID hat eine falsche Prüfziffer"),
        (lambda v: v + "7", "Marktlokations-ID hat 12 Stellen"),
        (lambda v: "0" + v[1:], "Marktlokations-ID beginnt mit 0"),
        (lambda v: v[:5] + "X" + v[6:], "Marktlokations-ID enthält einen Buchstaben"),
        (lambda v: f"{v[:3]} {v[3:7]} {v[7:]}", "Marktlokations-ID enthält Leerzeichen"),
        (lambda v: v[:5] + "-" + v[6:], "Marktlokations-ID enthält ein Sonderzeichen"),
        # Digits for str.isdigit(), but not 0-9.
        (
            lambda v: v.translate({ord("0") + i: ord("٠") + i for i in range(10)}),
            "Marktlokations-ID besteht aus nicht lateinischen Ziffern",
        ),
    )
    for change, description in cases:
        chain = inj.take()
        value = change(chain.malo["malo_id"])
        defect = inj.set(chain, "malo", "malo_id", value, "invalid_malo_id", description)
        inj.expect_part("DQ-012", chain, "malo", "malo_id", defect)

    for size in (2, 2, 2, 2, 3):
        first = inj.take()
        group = [first, *(inj.take(where=_same_division(first)) for _ in range(size - 1))]
        group.sort(key=lambda c: str(c.malo["malo_key"]))
        for chain in group[1:]:
            defect = inj.set(
                chain,
                "malo",
                "malo_id",
                group[0].malo["malo_id"],
                "duplicate_malo_id",
                "Marktlokations-ID bereits bei einer anderen Marktlokation vergeben",
            )
            inj.expect_part("DQ-013", chain, "malo", "malo_id", defect)

    old = inj.take()
    new = inj.take(where=_same_division(old))
    change_date = date(2024, 6, 30)
    for row in (old.malo, old.location_assignment, old.pod_assignment):
        row["valid_to"] = change_date
    for row in (new.malo, new.location_assignment, new.pod_assignment):
        row["valid_from"] = change_date + DAY
    new.malo["changed_on"] = date(2024, 7, 15)
    defect = inj.set(
        new,
        "malo",
        "malo_id",
        old.malo["malo_id"],
        "reused_malo_id",
        "Marktlokations-ID einer beendeten Marktlokation erneut vergeben",
    )
    # As above, the record with the smallest key is not the one that is reported.
    reported = max(old, new, key=lambda c: str(c.malo["malo_key"]))
    inj.expect_part("DQ-013", reported, "malo", "malo_id", defect)


def _missing_assignments(inj: Injector) -> None:
    for _ in range(4):
        chain = inj.take()
        inj.remove(E.LOCATION_ASSIGNMENT, chain.location_assignment)
        defect = inj.defect(
            "missing_location_assignment",
            "Zuordnung zwischen Marktlokation und Messlokation entfernt",
            E.LOCATION_ASSIGNMENT,
            chain.location_assignment["assignment_key"],
            None,
            {"action": "remove_record"},
        )
        inj.expect_part("DQ-014", chain, "malo", None, defect)
        inj.expect_part("DQ-014", chain, "melo", None, defect)

    for _ in range(3):
        chain = inj.take()
        start = chain.location_assignment["valid_from"]

        def fits(c: Chain, division: Division = chain.division, start: date = start) -> bool:
            return c.division == division and c.malo["valid_from"] <= start

        wrong = inj.take(Trait.PREDECESSOR_OTHER_ACCOUNT, fits)
        defect = inj.set(
            chain,
            "location_assignment",
            "malo_key",
            wrong.malo["malo_key"],
            "assigned_to_wrong_malo",
            "Messlokation einer falschen Marktlokation zugeordnet",
        )
        inj.expect_part("DQ-014", chain, "malo", None, defect)

    for _ in range(3):
        template = inj.take().melo
        row = inj.add(E.METERING_LOCATION, template, melo_id=template["melo_id"][:-1] + "Z")
        defect = inj.defect(
            "unassigned_metering_location",
            "Zusätzliche Messlokation ohne Zuordnung zu einer Marktlokation",
            E.METERING_LOCATION,
            row["melo_key"],
            None,
            {"action": "add_record"},
        )
        inj.expect("DQ-014", E.METERING_LOCATION, row, None, defect)


def _division_conflicts(inj: Injector) -> None:
    installation = E.INSTALLATION.value

    def flip(part: str) -> tuple[Chain, str]:
        chain = inj.take()
        value = other_division(getattr(chain, part)["division"])
        label = _label(_ENTITY_OF[part])
        return chain, inj.set(chain, part, "division", value, "division_conflict", f"Falsche Sparte: {label}")

    for _ in range(3):
        for part in ("contract", "device"):
            chain, defect = flip(part)
            inj.expect_part("DQ-015", chain, part, "division", defect, installation)
        chain, defect = flip("pod")  # also differs from the market location of the assignment
        inj.expect_part("DQ-015", chain, "pod", "division", defect, installation)
        inj.expect_part("DQ-015", chain, "pod_assignment", None, defect)
        chain, defect = flip("melo")
        inj.expect_part("DQ-015", chain, "location_assignment", None, defect)
    for _ in range(2):
        chain, defect = flip("malo")
        inj.expect_part("DQ-015", chain, "location_assignment", None, defect)
        inj.expect_part("DQ-015", chain, "pod_assignment", None, defect)
    chain, defect = flip("installation")  # one wrong parent, three children disagree
    for part in ("contract", "device", "pod"):
        inj.expect_part("DQ-015", chain, part, "division", defect, installation)


# --- possible duplicates ------------------------------------------------------------------


def _transcribe(text: str) -> str:
    pairs = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
    return "".join(pairs.get(c, c) for c in text)


def _swap_letters(text: str) -> str:
    """Typing error in the middle of a word: Lüdtke -> Lütdke."""
    i = len(text) // 2
    while text[i] == text[i + 1]:
        i -= 1
    return text[:i] + text[i + 1] + text[i] + text[i + 2 :]


def _drop_letter(text: str) -> str:
    i = len(text) // 2 + 1
    return text[:i] + text[i + 1 :]


def _long_name(chain: Chain) -> bool:
    name = chain.partner["last_name"]
    return name is not None and len(name) >= 9 and name.isascii()


def _legal_form(chain: Chain, suffix: str) -> bool:
    return str(chain.partner["organization_name"] or "").endswith(f" {suffix}")


@dataclass(frozen=True)
class _PartnerCopy:
    kind: str
    description: str
    where: Callable[[Chain], bool]
    change: Callable[[Row], Row]
    with_contract: bool = True


def _partner_copies() -> tuple[_PartnerCopy, ...]:
    umlaut = "Dublette mit umschriebenen Umlauten (ä/ae, ß/ss)"
    typo = "Dublette mit Tippfehler im Nachnamen"
    legal = "Dublette mit anderer Schreibweise der Rechtsform"

    def replace_name(old: str, new: str) -> Callable[[Row], Row]:
        return lambda r: {"organization_name": r["organization_name"].removesuffix(old) + new}

    def has_umlaut(chain: Chain) -> bool:
        name = chain.partner["last_name"]
        return name is not None and _transcribe(name) != name

    return (
        _PartnerCopy("exact_copy", "Exakte Kopie mit neuer Nummer", lambda c: True, lambda r: {}),
        _PartnerCopy("exact_copy", "Exakte Kopie mit neuer Nummer", lambda c: True, lambda r: {}, False),
        *(
            _PartnerCopy(
                "umlaut_transcription",
                umlaut,
                has_umlaut,
                lambda r: {
                    name: _transcribe(r[name]) for name in ("first_name", "last_name", "street", "city")
                },
                with_contract,
            )
            for with_contract in (True, True, False)
        ),
        _PartnerCopy("typo", typo, _long_name, lambda r: {"last_name": _swap_letters(r["last_name"])}),
        _PartnerCopy("typo", typo, _long_name, lambda r: {"last_name": _drop_letter(r["last_name"])}),
        _PartnerCopy("typo", typo, _long_name, lambda r: {"last_name": _swap_letters(r["last_name"])}, False),
        _PartnerCopy(
            "legal_form_variant",
            legal,
            lambda c: _legal_form(c, "GmbH"),
            replace_name("GmbH", "Gesellschaft mit beschränkter Haftung"),
        ),
        _PartnerCopy(
            "legal_form_variant", legal, lambda c: _legal_form(c, "GmbH"), replace_name(" GmbH", ", G.m.b.H.")
        ),
        _PartnerCopy(
            "legal_form_variant",
            legal,
            lambda c: _legal_form(c, "AG"),
            replace_name("AG", "Aktiengesellschaft"),
            False,
        ),
        *(
            _PartnerCopy(
                "street_abbreviation",
                "Dublette mit abgekürztem Straßennamen",
                lambda c: c.partner["street"].endswith("straße"),
                lambda r: {"street": r["street"].removesuffix("straße") + "str."},
            )
            for _ in range(2)
        ),
        _PartnerCopy(
            "upper_case",
            "Dublette in Großbuchstaben",
            _long_name,
            lambda r: {name: r[name].upper() for name in ("first_name", "last_name")},
        ),
    )


def _duplicates(inj: Injector) -> None:
    def pair(entity_type: EntityType, original: Row, copy: Row, kind: str, defect: str) -> None:
        inj.pairs.append(
            {
                "entity_type": entity_type.value,
                "key_a": key_of(entity_type, original),
                "key_b": key_of(entity_type, copy),
                "kind": kind,
                "caused_by": defect,
            }
        )

    for case in _partner_copies():
        chain = inj.take(where=case.where)
        copy = inj.add(E.BUSINESS_PARTNER, chain.partner | case.change(chain.partner))
        number = copy["partner_number"]
        defect = inj.defect(
            f"duplicate_{case.kind}",
            case.description,
            E.BUSINESS_PARTNER,
            number,
            None,
            {"action": "add_record"},
        )
        inj.expect("DQ-002", E.BUSINESS_PARTNER, chain.partner, None, defect, number)
        pair(E.BUSINESS_PARTNER, chain.partner, copy, case.kind, defect)
        if not case.with_contract:
            inj.expect("DQ-019", E.BUSINESS_PARTNER, copy, None, defect)
            continue
        # The earlier contract of the same customer was kept under the second number.
        account = inj.add(E.CONTRACT_ACCOUNT, chain.account, partner_number=number)
        inj.add(
            E.CONTRACT,
            chain.contract,
            account_number=account["account_number"],
            valid_from=chain.installation["valid_from"],
            valid_to=chain.contract["valid_from"] - DAY,
        )

    def abbreviated(chain: Chain) -> bool:
        return bool(chain.connection_object["street"].endswith("straße"))

    def with_umlaut(chain: Chain) -> bool:
        site = chain.connection_object
        return _transcribe(site["street"]) != site["street"] and not abbreviated(chain)

    sites: tuple[tuple[str, str, Callable[[Chain], bool], Callable[[Row], Row], bool], ...] = (
        ("exact_copy", "Exakte Kopie mit neuer Nummer", lambda c: True, lambda r: {}, True),
        (
            "street_abbreviation",
            "Gleiche Anschrift mit abgekürztem Straßennamen",
            abbreviated,
            lambda r: {"street": r["street"].removesuffix("straße") + "str."},
            True,
        ),
        (
            "umlaut_transcription",
            "Gleiche Anschrift mit umschriebenen Umlauten",
            with_umlaut,
            lambda r: {"street": _transcribe(r["street"]), "city": _transcribe(r["city"])},
            False,
        ),
    )
    for kind, description, where, change, with_location in sites:
        chain = inj.take(where=where)
        original = chain.connection_object
        copy = inj.add(E.CONNECTION_OBJECT, original | change(original))
        number = copy["connection_object_number"]
        defect = inj.defect(
            f"duplicate_{kind}", description, E.CONNECTION_OBJECT, number, None, {"action": "add_record"}
        )
        pair(E.CONNECTION_OBJECT, original, copy, kind, defect)
        if with_location:
            inj.add(E.DEVICE_LOCATION, chain.device_location, connection_object_number=number)
        else:
            inj.expect("DQ-019", E.CONNECTION_OBJECT, copy, None, defect)


def inject_defects(base: Baseline) -> Injector:
    """Apply all defects in a fixed order. Changes the records of `base` in place."""
    injector = Injector(base)
    for step in (
        _duplicates,  # first, because it needs partners with particular names
        _identity_gaps,
        _core_references,
        _contract_dates,
        _contract_overlaps,
        _device_conflicts,
        _malo_ids,
        _missing_assignments,
        _division_conflicts,
        _address_defects,
        _device_gaps,
        _inverted_ranges,
        _outside_parent,
        _secondary_references,
        _isolated_records,
        _profile_gaps,
    ):
        step(injector)
    return injector
