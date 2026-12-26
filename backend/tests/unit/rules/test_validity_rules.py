"""DQ-006, DQ-012, DQ-018."""

from datetime import date

import pytest
from app.domain.enums import EntityType as E
from rule_helpers import START, chain, findings, spots


class TestDQ006ContractPeriod:
    def test_open_ended_contract_is_valid(self) -> None:
        assert spots("DQ-006", chain()) == []

    def test_missing_start(self) -> None:
        assert spots("DQ-006", chain(contracts={"valid_from": None})) == [("C1", "valid_from")]

    def test_end_before_start(self) -> None:
        assert spots("DQ-006", chain(contracts={"valid_to": date(2019, 12, 31)})) == [("C1", "valid_to")]

    def test_contract_of_one_day_is_valid(self) -> None:
        assert spots("DQ-006", chain(contracts={"valid_to": START})) == []


class TestDQ012MaloIdFormat:
    # Published examples: BDEW guide V1.3 ch. 9.1 and UTILMD MIG Strom S2.2 p. 76. The third one is
    # constructed for the case "difference is 10, check digit is 0".
    @pytest.mark.parametrize("value", ["41373559241", "20072281644", "90000000100"])
    def test_correct_ids_are_valid(self, value: str) -> None:
        assert spots("DQ-012", chain(market_locations={"malo_id": value})) == []

    @pytest.mark.parametrize(
        "value",
        [None, "", "1234567890", "123456789012", "1234567890A", "12345 78901", "١٢٣٤٥٦٧٨٩٠١", "00000000000"],
    )
    def test_everything_else_is_reported(self, value: str | None) -> None:
        assert spots("DQ-012", chain(market_locations={"malo_id": value})) == [("ML1", "malo_id")]

    @pytest.mark.parametrize("last_digit", "023456789")
    def test_every_wrong_check_digit_is_reported(self, last_digit: str) -> None:
        data = chain(market_locations={"malo_id": f"4137355924{last_digit}"})
        [finding] = findings("DQ-012", data)
        assert finding.evidence == {"reason": "check_digit"}

    def test_check_digit_can_be_switched_off(self) -> None:
        data = chain(market_locations={"malo_id": "41373559242"})
        assert findings("DQ-012", data, {"verify_check_digit": False}) == []

    def test_leading_zero_is_named_in_the_evidence(self) -> None:
        [finding] = findings("DQ-012", chain(market_locations={"malo_id": "01373559241"}))
        assert finding.evidence["leading_zero"] is True


class TestDQ018ValidityPeriods:
    def test_consistent_periods_have_no_finding(self) -> None:
        assert spots("DQ-018", chain()) == []

    @pytest.mark.parametrize(
        "entity",
        [
            "installations",
            "devices",
            "points_of_delivery",
            "market_locations",
            "metering_locations",
            "location_assignments",
            "pod_assignments",
        ],
    )
    def test_end_before_start_is_reported_once_without_consequences(self, entity: str) -> None:
        # An unusable parent range must not produce findings on its children.
        assert [f for _, f in spots("DQ-018", chain(**{entity: {"valid_to": date(2019, 1, 1)}}))] == [
            "valid_to"
        ]

    def test_reversed_contract_is_left_to_dq006(self) -> None:
        assert spots("DQ-018", chain(contracts={"valid_to": date(2019, 1, 1)})) == []

    def test_contract_starting_before_its_installation(self) -> None:
        [finding] = findings("DQ-018", chain(contracts={"valid_from": date(2019, 12, 31)}))
        assert (finding.entity_id, finding.field, finding.discriminator) == (
            "C1",
            "valid_from",
            "installations",
        )

    def test_open_contract_on_an_ended_installation(self) -> None:
        data = chain(installations={"valid_to": date(2024, 12, 31)})
        assert spots("DQ-018", data) == [("C1", "valid_to")]

    def test_same_end_day_is_inside(self) -> None:
        end = {"valid_to": date(2024, 12, 31)}
        assert spots("DQ-018", chain(installations=end, contracts=end)) == []

    def test_both_boundaries_violated_reports_only_the_first(self) -> None:
        data = chain(
            contracts={"valid_from": date(2019, 1, 1)}, installations={"valid_to": date(2024, 12, 31)}
        )
        assert spots("DQ-018", data) == [("C1", "valid_from")]

    def test_assignment_is_compared_with_both_locations(self) -> None:
        data = chain(location_assignments={"valid_from": date(2019, 1, 1)})
        assert [f.discriminator for f in findings("DQ-018", data)] == [
            E.MARKET_LOCATION.value,
            E.METERING_LOCATION.value,
        ]

    def test_child_without_start_and_missing_parent_are_skipped(self) -> None:
        ended = {"valid_to": date(2024, 12, 31)}
        assert spots("DQ-018", chain(contracts={"valid_from": None}, installations=ended)) == []
        assert spots("DQ-018", chain(contracts={"installation_number": "NOPE"}, installations=ended)) == []
