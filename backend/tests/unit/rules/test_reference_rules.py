"""DQ-003, DQ-004, DQ-005, DQ-008, DQ-009, DQ-010, DQ-019."""

import pytest
from app.domain.enums import EntityType as E
from rule_helpers import another, chain, findings, run_rule, spots

SIMPLE_REFERENCES = [
    ("DQ-003", "contract_accounts", "partner_number", "CA1"),
    ("DQ-004", "contracts", "account_number", "C1"),
    ("DQ-005", "contracts", "installation_number", "C1"),
    ("DQ-008", "device_locations", "connection_object_number", "DL1"),
    ("DQ-009", "premises", "connection_object_number", "P1"),
    ("DQ-010", "installations", "premise_number", "I1"),
]
OTHER_REFERENCES = [
    ("devices", "device_location_number", "D1"),
    ("devices", "installation_number", "D1"),
    ("points_of_delivery", "installation_number", "POD1"),
    ("location_assignments", "malo_key", "LA1"),
    ("location_assignments", "melo_key", "LA1"),
    ("pod_assignments", "pod_key", "PA1"),
    ("pod_assignments", "market_object_key", "PA1"),
]


@pytest.mark.parametrize(("code", "entity", "field", "key"), SIMPLE_REFERENCES)
class TestSimpleReferences:
    def test_existing_reference_has_no_finding(self, code: str, entity: str, field: str, key: str) -> None:
        assert spots(code, chain()) == []

    def test_unknown_key_is_reported_with_the_key(self, code: str, entity: str, field: str, key: str) -> None:
        [finding] = findings(code, chain(**{entity: {field: "NOPE"}}))
        assert (finding.entity_type, finding.entity_id, finding.field) == (E(entity), key, field)
        assert finding.evidence == {"reference": "NOPE", "reason": "not_found"}

    @pytest.mark.parametrize("value", [None, "", "  "])
    def test_blank_reference(self, code: str, entity: str, field: str, key: str, value: str | None) -> None:
        [finding] = findings(code, chain(**{entity: {field: value}}))
        assert finding.evidence == {"reference": None, "reason": "blank"}


class TestDQ019OtherReferences:
    def test_connected_records_have_no_finding(self) -> None:
        assert spots("DQ-019", chain()) == []

    @pytest.mark.parametrize(("entity", "field", "key"), OTHER_REFERENCES)
    @pytest.mark.parametrize("value", ["NOPE", None])
    def test_unresolved_reference(self, entity: str, field: str, key: str, value: str | None) -> None:
        data = chain(**{entity: {field: value}})
        assert spots("DQ-019", data, {"isolated": []}) == [(key, field)]

    def test_market_object_is_looked_up_by_its_type(self) -> None:
        # ML1 exists, but as a market location and not as a metering location.
        assert spots("DQ-019", chain(pod_assignments={"market_object_type": "MELO"})) == [
            ("PA1", "market_object_key")
        ]
        melo = {"market_object_type": "MELO", "market_object_key": "MT1"}
        assert spots("DQ-019", chain(pod_assignments=melo)) == []

    def test_device_in_stock_is_not_an_orphan(self) -> None:
        data = chain()
        another(data, E.DEVICE, device_number="D2", device_location_number=None, installation_number=" ")
        assert spots("DQ-019", data) == []
        assert spots("DQ-019", data, {"allow_uninstalled_devices": False}) == [
            ("D2", "device_location_number"),
            ("D2", "installation_number"),
        ]

    def test_without_type_only_the_type_is_reported(self) -> None:
        assert spots("DQ-019", chain(pod_assignments={"market_object_type": None})) == [
            ("PA1", "market_object_type")
        ]


class TestDQ019IsolatedRecords:
    @pytest.mark.parametrize(
        ("removed", "isolated"),
        [
            ([E.CONTRACT_ACCOUNT], "BP1"),
            ([E.CONTRACT], "CA1"),
            ([E.PREMISE, E.DEVICE_LOCATION], "CO1"),
            ([E.INSTALLATION], "P1"),
            ([E.POD_ASSIGNMENT], "POD1"),
        ],
    )
    def test_record_without_dependants(self, removed: list[E], isolated: str) -> None:
        data = chain()
        for entity_type in removed:
            data[entity_type] = []
        assert (isolated, None) in spots("DQ-019", data)

    def test_connection_object_with_only_a_device_location_is_in_use(self) -> None:
        data = chain()
        data[E.PREMISE] = []
        assert ("CO1", None) not in spots("DQ-019", data)

    def test_isolation_check_is_configurable(self) -> None:
        data = chain()
        another(data, E.BUSINESS_PARTNER, partner_number="BP2")
        assert spots("DQ-019", data) == [("BP2", None)]
        result = run_rule("DQ-019", data, {"isolated": ["premises"]})
        assert result.findings == ()
        # devices, points of delivery, both assignment groups and premises
        assert result.checked_records == 5
