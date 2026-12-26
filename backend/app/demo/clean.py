"""Clean synthetic baseline: internally consistent master data of a fictional utility.

The model is built from 500 supply chains (partner -> account -> contract -> installation ->
point of delivery -> market location -> metering location). Some chains get an additional
property (`Trait`) such as an ended predecessor contract or a second metering location.
Chains without any trait are the "plain" ones that the corruption step works on.
"""

import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Any, ClassVar

from app.demo import pools
from app.domain.catalog import CATALOG
from app.domain.enums import Division, EntityType, MarketObjectType, PartnerType

type Row = dict[str, Any]

SUPPLY_CHAINS = 500
ORGANIZATION_COUNT = 65
SPARE_PARTNERS = 4
SPARE_ADDRESSES = 6
LAST_CHANGE = date(2025, 12, 15)
MARKET_ROLES_START = date(2018, 2, 1)  # synthetic market objects do not start earlier
PLANNED_END = date(2028, 12, 31)

# Invented 13-digit market partner codes. Real codes do not start with 00000.
NETWORK_OPERATORS = {Division.STROM: "0000000011011", Division.GAS: "0000000012018"}
SUPPLIERS = ("0000000021010", "0000000021027")
METERING_OPERATORS = ("0000000031019", "0000000031026")


class Trait(StrEnum):
    PREDECESSOR_SAME_ACCOUNT = "predecessor_same_account"
    PREDECESSOR_OTHER_ACCOUNT = "predecessor_other_account"
    SHARED_METER = "shared_meter"  # predecessor of another account, and the MeLo serves two MaLos
    SECOND_METERING = "second_metering"  # additional metering-only installation and MeLo
    SECOND_ACCOUNT = "second_account"  # partner also owns the account of an ended contract
    PLANNED_END = "planned_end"  # the whole chain ends on a known date
    PLAIN = "plain"


@dataclass(slots=True)
class Chain:
    """References to the rows of one supply chain (the same dict objects as in the data set)."""

    trait: Trait
    division: Division
    partner: Row
    account: Row
    contract: Row
    connection_object: Row
    premise: Row
    installation: Row
    device_location: Row
    device: Row
    pod: Row
    malo: Row
    melo: Row
    location_assignment: Row
    pod_assignment: Row
    predecessor: Row | None = None


@dataclass(slots=True)
class Baseline:
    records: dict[EntityType, list[Row]]
    chains: list[Chain]
    spare_partners: list[Row] = field(default_factory=list)
    spare_addresses: list[Row] = field(default_factory=list)


class Numbers:
    """Business keys. Leading zeros are intentional: an import must not lose them."""

    PREFIXES: ClassVar[dict[EntityType, str]] = {
        EntityType.BUSINESS_PARTNER: "001",
        EntityType.CONTRACT_ACCOUNT: "00020",
        EntityType.CONNECTION_OBJECT: "004",
        EntityType.PREMISE: "005",
        EntityType.INSTALLATION: "006",
        EntityType.CONTRACT: "007",
        EntityType.DEVICE_LOCATION: "008",
        EntityType.DEVICE: "009",
        EntityType.POINT_OF_DELIVERY: "POD-",
        EntityType.MARKET_LOCATION: "MALO-",
        EntityType.METERING_LOCATION: "MELO-",
        EntityType.LOCATION_ASSIGNMENT: "MLZ-",
        EntityType.POD_ASSIGNMENT: "PMZ-",
    }

    @classmethod
    def key(cls, entity_type: EntityType, number: int) -> str:
        return f"{cls.PREFIXES[entity_type]}{number:07d}"


def make_malo_id(serial: int) -> str:
    """Fictional MaLo ID: 11 digits, first digit not 0, last digit is the BDEW check digit.

    Calculated here and not imported from `app.quality`, so that the generator stays an
    independent check of the rule.
    """
    body = f"{5_000_000_000 + serial:010d}"
    weighted = sum(int(digit) * (2 if index % 2 else 1) for index, digit in enumerate(body))
    return f"{body}{-weighted % 10}"


def make_melo_id(serial: int, postal_code: str) -> str:
    """Fictional MeLo ID with the usual outer shape: DE + 31 characters, 33 in total."""
    return f"DE000000{postal_code}DEMO{serial:016d}"


def random_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def changed_on(rng: random.Random, not_before: date | None = None) -> date:
    return random_date(rng, max(not_before or date.min, date(2022, 1, 1)), LAST_CHANGE)


def ascii_slug(text: str) -> str:
    replacements = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "ı": "i"}
    folded = "".join(replacements.get(c, c) for c in text.lower())
    return "".join(c for c in folded if c.isascii() and c.isalnum())


def _addresses(rng: random.Random, count: int) -> Iterator[Row]:
    """Clearly different addresses.

    A street and a house number occur only once per town, and the pair of both only once overall.
    """
    towns = list(pools.CITIES.items())
    plans = []
    for city, postal_code in towns:
        streets = rng.sample(pools.STREETS, len(pools.STREETS))
        numbers = rng.sample(range(1, 140), len(streets))
        plans.append((city, postal_code, list(zip(streets, numbers, strict=True))))
    used: set[tuple[str, int]] = set()
    produced = 0
    for position in range(len(pools.STREETS)):
        for city, postal_code, plan in plans:
            street, number = plan[position]
            if (street, number) in used:
                continue
            used.add((street, number))
            suffix = rng.choice(("", "", "", "", "a", "b"))
            yield {
                "street": street,
                "house_number": f"{number}{suffix}",
                "postal_code": postal_code,
                "city": city,
                "country": "DE",
            }
            produced += 1
            if produced == count:
                return
    raise RuntimeError("address pool is too small")


class _PartnerFactory:
    """Partners whose names are never close to each other: every full name is unique and a
    surname occurs only once per town."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._organizations = rng.sample(pools.ORGANIZATIONS, len(pools.ORGANIZATIONS))
        self._surnames = {city: rng.sample(pools.SURNAMES, len(pools.SURNAMES)) for city in pools.CITIES}
        self._full_names: set[tuple[str, str]] = set()

    def _contact(self, local_part: str, domain: str) -> Row:
        email = f"{local_part}@{domain}" if self._rng.random() < 0.7 else None
        phone = f"+49 000 {self._rng.randint(1_000_000, 9_999_999)}" if self._rng.random() < 0.8 else None
        return {"email": email, "phone": phone}

    def organization(self, address: Row) -> Row:
        name, legal_form = self._organizations.pop()
        return {
            "partner_type": PartnerType.ORGANIZATION.value,
            "organization_name": f"{name} {legal_form}",
            "first_name": None,
            "last_name": None,
            **address,
            **self._contact("kontakt", f"{ascii_slug(name)}.example"),
            "changed_on": changed_on(self._rng),
        }

    def person(self, address: Row) -> Row:
        last_name = self._surnames[address["city"]].pop()
        first_name = self._rng.choice(pools.FIRST_NAMES)
        while (first_name, last_name) in self._full_names:
            first_name = self._rng.choice(pools.FIRST_NAMES)
        self._full_names.add((first_name, last_name))
        domain = self._rng.choice(("post.example", "mailbox.example", "nordnetz.example"))
        return {
            "partner_type": PartnerType.PERSON.value,
            "organization_name": None,
            "first_name": first_name,
            "last_name": last_name,
            **address,
            **self._contact(f"{ascii_slug(first_name)}.{ascii_slug(last_name)}", domain),
            "changed_on": changed_on(self._rng),
        }


def _trait_of(index: int) -> Trait:
    """Chains 0-199 share their connection object pairwise (i and i + 100)."""
    if index < 50:
        return Trait.PREDECESSOR_SAME_ACCOUNT
    if index < 60:
        return Trait.SHARED_METER
    if index < 100:
        return Trait.PREDECESSOR_OTHER_ACCOUNT
    if index < 150:
        return Trait.SECOND_METERING
    if index < 200:
        return Trait.SECOND_ACCOUNT
    if index < 230:
        return Trait.PLANNED_END
    return Trait.PLAIN


class _Builder:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.rows: dict[EntityType, list[Row]] = {et: [] for et in EntityType}
        # Shuffled numbers, so that keys do not reveal how the data was constructed.
        self._numbers: dict[EntityType, list[int]] = {}
        self._serials = iter(self.rng.sample(range(1, 90_000_000), 2000))

    def shuffled_keys(self, entity_type: EntityType, count: int) -> None:
        self._numbers[entity_type] = self.rng.sample(range(1, count + 1), count)

    def add(self, entity_type: EntityType, **values: Any) -> Row:
        definition = CATALOG[entity_type]
        row: Row = dict.fromkeys(definition.field_names)
        row |= {definition.key: Numbers.key(entity_type, self._numbers[entity_type].pop())}
        row |= values
        self.rows[entity_type].append(row)
        return row

    def serial(self) -> int:
        return next(self._serials)

    def device(self, installation: Row, location: Row, since: date) -> Row:
        division = installation["division"]
        device_type, registers = self.rng.choice(pools.DEVICE_TYPES[division])
        valid_from = random_date(self.rng, since, max(since, date(2025, 6, 30)))
        return self.add(
            EntityType.DEVICE,
            serial_number=f"DZ{division[0]}{self.serial():08d}",
            device_location_number=location["device_location_number"],
            installation_number=installation["installation_number"],
            division=division,
            device_type=device_type,
            manufacturer=self.rng.choice(pools.MANUFACTURERS),
            register_count=registers,
            valid_from=valid_from,
            valid_to=installation["valid_to"],
            changed_on=changed_on(self.rng, valid_from),
        )

    def melo(self, division: Division, postal_code: str, since: date) -> Row:
        return self.add(
            EntityType.METERING_LOCATION,
            melo_id=make_melo_id(self.serial(), postal_code),
            division=division.value,
            metering_operator_code=self.rng.choice(METERING_OPERATORS),
            valid_from=since,
            changed_on=changed_on(self.rng, since),
        )

    def assign_locations(self, malo: Row, melo: Row) -> Row:
        return self.add(
            EntityType.LOCATION_ASSIGNMENT,
            malo_key=malo["malo_key"],
            melo_key=melo["melo_key"],
            valid_from=max(malo["valid_from"], melo["valid_from"]),
            valid_to=malo["valid_to"],
        )

    def pod(self, installation: Row, market_object: Row, kind: MarketObjectType) -> tuple[Row, Row]:
        prefix = kind.value.lower()
        pod = self.add(
            EntityType.POINT_OF_DELIVERY,
            external_id=market_object[f"{prefix}_id"],
            installation_number=installation["installation_number"],
            division=installation["division"],
            valid_from=installation["valid_from"],
            valid_to=installation["valid_to"],
            changed_on=changed_on(self.rng, installation["valid_from"]),
        )
        assignment = self.add(
            EntityType.POD_ASSIGNMENT,
            pod_key=pod["pod_key"],
            market_object_type=kind.value,
            market_object_key=market_object[f"{prefix}_key"],
            valid_from=market_object["valid_from"],
            valid_to=installation["valid_to"],
        )
        return pod, assignment

    def installation(self, premise: Row, division: Division, since: date, until: date | None) -> Row:
        return self.add(
            EntityType.INSTALLATION,
            premise_number=premise["premise_number"],
            division=division.value,
            installation_type=self.rng.choice(pools.INSTALLATION_TYPES[division]),
            valid_from=since,
            valid_to=until,
            changed_on=changed_on(self.rng, since),
        )

    def account(self, partner: Row) -> Row:
        return self.add(
            EntityType.CONTRACT_ACCOUNT,
            partner_number=partner["partner_number"],
            account_category=self.rng.choice(("01", "02")),
            payment_terms=self.rng.choice(("ZB14", "ZB30")),
            dunning_procedure=self.rng.choice(("MV01", "MV02")),
            currency="EUR",
            changed_on=changed_on(self.rng),
        )

    def contract(self, account: Row, installation: Row, since: date, until: date | None) -> Row:
        return self.add(
            EntityType.CONTRACT,
            account_number=account["account_number"],
            installation_number=installation["installation_number"],
            division=installation["division"],
            valid_from=since,
            valid_to=until,
            changed_on=changed_on(self.rng, since),
        )

    def connection_object(self, address: Row) -> tuple[Row, Row]:
        site = self.add(EntityType.CONNECTION_OBJECT, **address, changed_on=changed_on(self.rng))
        return site, self.device_location(site)

    def device_location(self, site: Row) -> Row:
        return self.add(
            EntityType.DEVICE_LOCATION,
            connection_object_number=site["connection_object_number"],
            location_note=self.rng.choice(pools.DEVICE_LOCATION_NOTES),
            changed_on=changed_on(self.rng),
        )

    def premise(self, site: Row) -> Row:
        return self.add(
            EntityType.PREMISE,
            connection_object_number=site["connection_object_number"],
            floor=self.rng.choice(pools.FLOORS),
            location_note=self.rng.choice((None, *pools.PREMISE_NOTES)),
            changed_on=changed_on(self.rng),
        )

    def chain(self, index: int, partner: Row, site: Row, location: Row, division: Division) -> Chain:
        trait = _trait_of(index)
        until = PLANNED_END if trait is Trait.PLANNED_END else None
        since = random_date(self.rng, date(2004, 1, 1), date(2019, 6, 30))
        premise = self.premise(site)
        installation = self.installation(premise, division, since, until)
        account = self.account(partner)
        # At least 400 days after the installation: room for predecessors and injected duplicates.
        start = random_date(self.rng, max(since + timedelta(days=400), date(2012, 1, 1)), date(2025, 6, 30))
        contract = self.contract(account, installation, start, until)
        market_start = max(since, MARKET_ROLES_START)
        malo = self.add(
            EntityType.MARKET_LOCATION,
            malo_id=make_malo_id(self.serial()),
            division=division.value,
            network_operator_code=NETWORK_OPERATORS[division],
            supplier_code=self.rng.choice(SUPPLIERS),
            valid_from=market_start,
            valid_to=until,
            changed_on=changed_on(self.rng, market_start),
        )
        melo = self.melo(division, site["postal_code"], market_start)
        pod, pod_assignment = self.pod(installation, malo, MarketObjectType.MALO)
        return Chain(
            trait=trait,
            division=division,
            partner=partner,
            account=account,
            contract=contract,
            connection_object=site,
            premise=premise,
            installation=installation,
            device_location=location,
            device=self.device(installation, location, since),
            pod=pod,
            malo=malo,
            melo=melo,
            location_assignment=self.assign_locations(malo, melo),
            pod_assignment=pod_assignment,
        )

    def second_metering(self, chain: Chain) -> None:
        """Metering-only installation: its point of delivery leads to a second MeLo of the MaLo."""
        since = random_date(self.rng, date(2020, 1, 1), date(2024, 12, 31))
        installation = self.installation(chain.premise, chain.division, since, None)
        self.device(installation, chain.device_location, since)
        melo = self.melo(chain.division, chain.connection_object["postal_code"], since)
        self.pod(installation, melo, MarketObjectType.MELO)
        self.assign_locations(chain.malo, melo)

    def predecessor(self, chain: Chain, account: Row) -> None:
        since = chain.installation["valid_from"] + timedelta(days=self.rng.randint(0, 60))
        until = chain.contract["valid_from"] - timedelta(days=1)
        chain.predecessor = self.contract(account, chain.installation, since, until)


COUNTS: dict[EntityType, int] = {
    EntityType.BUSINESS_PARTNER: 500,
    EntityType.CONTRACT_ACCOUNT: 550,
    EntityType.CONNECTION_OBJECT: 400,
    EntityType.PREMISE: 500,
    EntityType.INSTALLATION: 550,
    EntityType.CONTRACT: 600,
    EntityType.DEVICE_LOCATION: 450,
    EntityType.DEVICE: 550,
    EntityType.POINT_OF_DELIVERY: 550,
    EntityType.MARKET_LOCATION: 500,
    EntityType.METERING_LOCATION: 550,
    EntityType.LOCATION_ASSIGNMENT: 560,  # 500 + 50 second MeLos + 10 shared MeLos
    EntityType.POD_ASSIGNMENT: 550,
}


def build_clean(seed: int) -> Baseline:
    builder = _Builder(seed)
    rng = builder.rng
    for entity_type, count in COUNTS.items():
        builder.shuffled_keys(entity_type, count)

    sites_needed = COUNTS[EntityType.CONNECTION_OBJECT]
    addresses = list(_addresses(rng, SUPPLY_CHAINS + SPARE_PARTNERS + SPARE_ADDRESSES))
    sites = [builder.connection_object(address) for address in addresses[:sites_needed]]
    # Chains 100-199 use the second premise of a site; their partners live elsewhere, so that no
    # two partners share an address.
    own_addresses = addresses[sites_needed:SUPPLY_CHAINS]
    spare = addresses[SUPPLY_CHAINS:]

    factory = _PartnerFactory(rng)
    organizations = set(rng.sample(range(SUPPLY_CHAINS), ORGANIZATION_COUNT))
    divisions = [Division.STROM if rng.random() < 0.65 else Division.GAS for _ in range(SUPPLY_CHAINS)]
    chains: list[Chain] = []
    for index in range(SUPPLY_CHAINS):
        second_unit = 100 <= index < 200
        site, location = sites[index if index < 100 else index - 100]
        if 100 <= index < 150:
            location = builder.device_location(site)
        address = own_addresses[index - 100] if second_unit else _address_of(site)
        values = factory.organization(address) if index in organizations else factory.person(address)
        partner = builder.add(EntityType.BUSINESS_PARTNER, **values)
        # Units that share a MeLo must have the same division: chain i + 100 uses the MeLo of chain i.
        division = divisions[index - 100] if 150 <= index < 160 else divisions[index]
        chains.append(builder.chain(index, partner, site, location, division))

    for index, chain in enumerate(chains):
        if chain.trait is Trait.PREDECESSOR_SAME_ACCOUNT:
            builder.predecessor(chain, chain.account)
        elif chain.trait in (Trait.PREDECESSOR_OTHER_ACCOUNT, Trait.SHARED_METER):
            # The previous customer moved to the neighbouring unit and kept the old account.
            builder.predecessor(chain, builder.account(chains[index + 100].partner))
        elif chain.trait is Trait.SECOND_METERING:
            builder.second_metering(chain)
        if chain.trait is Trait.SHARED_METER:
            builder.assign_locations(chains[index + 100].malo, chain.melo)

    baseline = Baseline(
        records=builder.rows,
        chains=chains,
        spare_partners=[factory.person(address) for address in spare[:SPARE_PARTNERS]],
        spare_addresses=spare[SPARE_PARTNERS:],
    )
    sort_records(baseline.records)
    return baseline


def _address_of(site: Row) -> Row:
    return {name: site[name] for name in ("street", "house_number", "postal_code", "city", "country")}


def sort_records(records: dict[EntityType, list[Row]]) -> None:
    for entity_type, rows in records.items():
        rows.sort(key=lambda row: str(row[CATALOG[entity_type].key]))
