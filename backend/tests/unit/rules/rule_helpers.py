"""A small, completely valid supply chain and helpers to break exactly one thing in it."""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType as E
from app.quality.engine import run_rules
from app.quality.registry import RULES
from app.quality.types import ActiveRule, DuplicatePair, Finding, RuleResult
from app.schemas.profiles import ProfileConfig

AS_OF = date(2026, 1, 1)
START = date(2020, 1, 1)
Data = dict[E, list[dict[str, Any]]]

ADDRESS = {
    "street": "Lindenweg",
    "house_number": "5",
    "postal_code": "20095",
    "city": "Musterstadt",
    "country": "DE",
}


def person(key: str = "BP1", **changes: Any) -> dict[str, Any]:
    return {
        "partner_number": key,
        "partner_type": "PERSON",
        "organization_name": None,
        "first_name": "Thomas",
        "last_name": "Müller",
        **ADDRESS,
        "email": None,
        "phone": None,
        "changed_on": date(2025, 6, 1),
        **changes,
    }


def organization(key: str = "BP1", **changes: Any) -> dict[str, Any]:
    names = {"organization_name": "Bäckerei Krume GmbH", "first_name": None, "last_name": None}
    return person(key, **({"partner_type": "ORGANIZATION"} | names | changes))


def dated(**values: Any) -> dict[str, Any]:
    return {"valid_from": START, "valid_to": None, "changed_on": date(2025, 6, 1)} | values


def chain(**overrides: dict[str, Any]) -> Data:
    """One record per entity type, all connected. Overrides: chain(contracts={"valid_from": None})."""
    records: dict[str, dict[str, Any]] = {
        "business_partners": person(),
        "contract_accounts": {
            "account_number": "CA1",
            "partner_number": "BP1",
            "account_category": "01",
            "payment_terms": "Z14",
            "dunning_procedure": "M1",
            "currency": "EUR",
            "changed_on": date(2025, 6, 1),
        },
        "connection_objects": {
            "connection_object_number": "CO1",
            **ADDRESS,
            "changed_on": date(2025, 6, 1),
        },
        "premises": {
            "premise_number": "P1",
            "connection_object_number": "CO1",
            "changed_on": date(2025, 6, 1),
        },
        "installations": dated(installation_number="I1", premise_number="P1", division="STROM"),
        "contracts": dated(
            contract_number="C1", account_number="CA1", installation_number="I1", division="STROM"
        ),
        "device_locations": {
            "device_location_number": "DL1",
            "connection_object_number": "CO1",
            "changed_on": date(2025, 6, 1),
        },
        "devices": dated(
            device_number="D1",
            serial_number="S-1",
            device_location_number="DL1",
            installation_number="I1",
            division="STROM",
            device_type="T1",
            manufacturer="Fiktiva",
            register_count=1,
        ),
        "points_of_delivery": dated(pod_key="POD1", installation_number="I1", division="STROM"),
        "market_locations": dated(
            malo_key="ML1", malo_id="12345678905", division="STROM", network_operator_code="N1"
        ),
        "metering_locations": dated(
            melo_key="MT1", melo_id="DE0001", division="STROM", metering_operator_code="M1"
        ),
        "location_assignments": {
            "assignment_key": "LA1",
            "malo_key": "ML1",
            "melo_key": "MT1",
            "valid_from": START,
            "valid_to": None,
        },
        "pod_assignments": {
            "assignment_key": "PA1",
            "pod_key": "POD1",
            "market_object_type": "MALO",
            "market_object_key": "ML1",
            "valid_from": START,
            "valid_to": None,
        },
    }
    unknown = set(overrides) - set(records)
    assert not unknown, unknown
    return {E(name): [row | overrides.get(name, {})] for name, row in records.items()}


def another(data: Data, entity_type: E, **changes: Any) -> dict[str, Any]:
    """Append a copy of the first record of the group with some fields changed."""
    row = data[entity_type][0] | changes
    data[entity_type].append(row)
    return row


def active(code: str, configuration: Mapping[str, Any] | None = None) -> ActiveRule:
    definition = RULES[code]
    return ActiveRule(definition, definition.severity, configuration or {})


def run_rule(
    code: str,
    data: Data,
    configuration: Mapping[str, Any] | None = None,
    profile: ProfileConfig | None = None,
    duplicates: Sequence[DuplicatePair] = (),
) -> RuleResult:
    [result] = run_rules(
        DatasetView(data), [active(code, configuration)], profile or ProfileConfig(), AS_OF, duplicates
    )
    return result


def findings(code: str, data: Data, configuration: Mapping[str, Any] | None = None) -> list[Finding]:
    return list(run_rule(code, data, configuration).findings)


def spots(
    code: str, data: Data, configuration: Mapping[str, Any] | None = None
) -> list[tuple[str, str | None]]:
    """(record key, field) of every finding."""
    return [(f.entity_id, f.field) for f in findings(code, data, configuration)]
