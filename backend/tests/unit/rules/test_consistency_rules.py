"""DQ-007, DQ-011, DQ-015."""

from datetime import date, timedelta
from typing import Any

import pytest
from app.domain.enums import EntityType as E
from app.quality.rules.consistency import MAX_PAIRS_PER_CONTRACT
from rule_helpers import START, Data, another, chain, findings, spots


def contracts(*periods: tuple[date | None, date | None]) -> Data:
    data = chain()
    template = data[E.CONTRACT][0]
    data[E.CONTRACT] = [
        template | {"contract_number": f"C{i}", "valid_from": start, "valid_to": end}
        for i, (start, end) in enumerate(periods, start=1)
    ]
    return data


class TestDQ007ContractOverlap:
    def test_successive_contracts_have_no_finding(self) -> None:
        data = contracts((START, date(2021, 12, 31)), (date(2022, 1, 1), None))
        assert spots("DQ-007", data) == []

    def test_overlap_is_reported_on_the_contract_starting_later(self) -> None:
        data = contracts((date(2022, 1, 1), None), (START, date(2022, 1, 15)))
        [finding] = findings("DQ-007", data)
        assert (finding.entity_id, finding.field, finding.discriminator) == ("C1", "valid_from", "C2")
        assert finding.evidence["overlap_from"] == "2022-01-01"
        assert finding.evidence["overlap_to"] == "2022-01-15"

    def test_same_start_is_reported_on_the_larger_key(self) -> None:
        [finding] = findings("DQ-007", contracts((START, None), (START, None)))
        assert (finding.entity_id, finding.discriminator) == ("C2", "C1")
        assert finding.evidence["overlap_to"] is None

    def test_shared_change_day_is_an_overlap_unless_allowed(self) -> None:
        day = date(2022, 1, 1)
        data = contracts((START, day), (day, None))
        assert spots("DQ-007", data) == [("C2", "valid_from")]
        assert spots("DQ-007", data, {"allow_same_day_change": True}) == []

    def test_every_overlapping_pair_is_reported(self) -> None:
        data = contracts((START, None), (date(2021, 1, 1), None), (date(2022, 1, 1), None))
        pairs = {(f.entity_id, f.discriminator) for f in findings("DQ-007", data)}
        assert pairs == {("C2", "C1"), ("C3", "C1"), ("C3", "C2")}

    def test_long_contract_overlaps_a_later_one_across_a_short_one(self) -> None:
        data = contracts((START, None), (date(2021, 1, 1), date(2021, 2, 1)), (date(2022, 1, 1), None))
        pairs = {(f.entity_id, f.discriminator) for f in findings("DQ-007", data)}
        assert pairs == {("C2", "C1"), ("C3", "C1")}

    def test_unusable_ranges_and_unknown_installations_are_skipped(self) -> None:
        assert spots("DQ-007", contracts((START, None), (None, None), (START, date(2019, 1, 1)))) == []
        data = contracts((START, None), (START, None))
        data[E.INSTALLATION] = []
        assert spots("DQ-007", data) == []

    def test_many_overlaps_are_limited_and_the_rest_is_named(self) -> None:
        amount = 200
        periods: list[tuple[date | None, date | None]] = [
            (START + timedelta(days=i), None) for i in range(amount)
        ]
        result = findings("DQ-007", contracts(*periods))
        assert len(result) < amount * MAX_PAIRS_PER_CONTRACT
        last = [f for f in result if f.entity_id == f"C{amount}"]
        assert len(last) == MAX_PAIRS_PER_CONTRACT
        assert last[0].evidence["further_overlaps_not_listed"] == amount - 1 - MAX_PAIRS_PER_CONTRACT
        assert f"Insgesamt überschneiden sich {amount - 1} frühere Verträge" in last[0].description


class TestDQ011Devices:
    def test_consistent_device_has_no_finding(self) -> None:
        assert spots("DQ-011", chain()) == []

    def test_reused_serial_is_reported_on_all_but_the_smallest_key(self) -> None:
        data = chain()
        another(data, E.DEVICE, device_number="D3")
        another(data, E.DEVICE, device_number="D2")
        assert spots("DQ-011", data) == [("D2", "serial_number"), ("D3", "serial_number")]
        assert spots("DQ-011", data, {"check_serial_reuse": False}) == []

    def test_one_device_in_two_installations_is_no_conflict(self) -> None:
        data = chain()
        another(data, E.INSTALLATION, installation_number="I2")
        another(data, E.DEVICE, device_number="D2", installation_number="I2")
        assert spots("DQ-011", data) == []
        assert spots("DQ-011", data, {"ignore_same_location": False}) == [("D2", "serial_number")]
        another(data, E.DEVICE, device_number="D3", installation_number="I2")
        assert spots("DQ-011", data) == [("D3", "serial_number")], "same installation twice"

    def test_same_serial_at_another_location_is_a_conflict(self) -> None:
        data = chain()
        another(data, E.INSTALLATION, installation_number="I2")
        another(data, E.DEVICE_LOCATION, device_location_number="DL2")
        another(data, E.DEVICE, device_number="D2", installation_number="I2", device_location_number="DL2")
        assert spots("DQ-011", data) == [("D2", "serial_number")]

    @pytest.mark.parametrize(
        "difference",
        [
            {"device_type": "T2"},
            {"serial_number": "S-2"},
            {"serial_number": None},
            {"valid_from": date(2019, 1, 1), "valid_to": date(2019, 12, 31)},  # reinstalled later
        ],
    )
    def test_no_conflict(self, difference: dict[str, Any]) -> None:
        data = chain()
        another(data, E.DEVICE, device_number="D2", **difference)
        assert spots("DQ-011", data) == []

    def test_device_location_at_another_connection_object(self) -> None:
        data = chain(device_locations={"connection_object_number": "CO2"})
        another(data, E.CONNECTION_OBJECT, connection_object_number="CO2")
        assert spots("DQ-011", data) == [("D1", "device_location_number")]
        assert spots("DQ-011", data, {"check_location_match": False}) == []

    @pytest.mark.parametrize(
        "broken",
        [
            {"device_locations": {"connection_object_number": "NOPE"}},
            {"premises": {"connection_object_number": None}},
            {"installations": {"premise_number": "NOPE"}},
            {"devices": {"device_location_number": "NOPE"}},
        ],
    )
    def test_broken_references_do_not_cascade(self, broken: dict[str, dict[str, Any]]) -> None:
        assert spots("DQ-011", chain(**broken)) == []


class TestDQ015Divisions:
    def test_same_division_has_no_finding(self) -> None:
        assert spots("DQ-015", chain()) == []

    @pytest.mark.parametrize(("entity", "key"), [("contracts", "C1"), ("devices", "D1")])
    def test_child_differs_from_installation(self, entity: str, key: str) -> None:
        [finding] = findings("DQ-015", chain(**{entity: {"division": "GAS"}}))
        assert (finding.entity_id, finding.field, finding.discriminator) == (key, "division", "installations")

    def test_point_of_delivery_also_conflicts_with_its_market_object(self) -> None:
        data = chain(points_of_delivery={"division": "GAS"})
        assert spots("DQ-015", data) == [("POD1", "division"), ("PA1", None)]

    def test_market_and_metering_location_differ(self) -> None:
        assert spots("DQ-015", chain(metering_locations={"division": "GAS"})) == [("LA1", None)]

    @pytest.mark.parametrize("changes", [{"division": None}, {"division": "GAS", "installation_number": "X"}])
    def test_blank_division_and_unknown_parent_are_skipped(self, changes: dict[str, Any]) -> None:
        assert spots("DQ-015", chain(contracts=changes)) == []
