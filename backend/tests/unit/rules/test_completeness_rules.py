"""DQ-001, DQ-014, DQ-016, DQ-017."""

import pytest
from app.domain.enums import EntityType as E
from app.quality.rules.completeness import AddressConfig
from pydantic import ValidationError
from rule_helpers import another, chain, findings, organization, person, run_rule, spots


class TestDQ001PartnerIdentity:
    def test_complete_person_and_organization_have_no_finding(self) -> None:
        assert spots("DQ-001", {E.BUSINESS_PARTNER: [person("BP1"), organization("BP2")]}) == []

    def test_one_finding_per_empty_name_field(self) -> None:
        data = {E.BUSINESS_PARTNER: [person(first_name=None, last_name="  ")]}
        assert spots("DQ-001", data) == [("BP1", "first_name"), ("BP1", "last_name")]

    def test_organization_needs_only_its_name(self) -> None:
        assert spots("DQ-001", {E.BUSINESS_PARTNER: [organization(organization_name="")]}) == [
            ("BP1", "organization_name")
        ]

    def test_missing_type_is_the_only_finding_even_when_all_names_are_empty(self) -> None:
        data = {E.BUSINESS_PARTNER: [person(partner_type=None, first_name=None, last_name=None)]}
        assert spots("DQ-001", data) == [("BP1", "partner_type")]

    def test_additional_common_field_can_be_configured(self) -> None:
        data = {E.BUSINESS_PARTNER: [person()]}
        assert spots("DQ-001", data, {"required_common": ["partner_type", "email"]}) == [("BP1", "email")]

    def test_finding_contains_no_personal_values(self) -> None:
        [finding] = findings("DQ-001", {E.BUSINESS_PARTNER: [person(first_name=None)]})
        text = f"{finding.description} {finding.evidence}"
        assert "Müller" not in text
        assert "Lindenweg" not in text
        assert "BP1" in finding.description
        assert "Vorname" in finding.description


class TestDQ014LocationAssignments:
    def test_assigned_locations_have_no_finding(self) -> None:
        assert spots("DQ-014", chain()) == []

    def test_unassigned_locations_are_reported_on_both_sides(self) -> None:
        data = chain()
        data[E.LOCATION_ASSIGNMENT] = []
        assert spots("DQ-014", data) == [("ML1", None), ("MT1", None)]

    def test_several_metering_locations_per_market_location_are_fine(self) -> None:
        data = chain()
        another(data, E.METERING_LOCATION, melo_key="MT2")
        another(data, E.LOCATION_ASSIGNMENT, assignment_key="LA2", melo_key="MT2")
        assert spots("DQ-014", data) == []

    def test_unmetered_supply_can_be_allowed(self) -> None:
        data = chain()
        data[E.LOCATION_ASSIGNMENT] = []
        result = run_rule("DQ-014", data, {"require_melo_for_malo": False})
        assert [f.entity_id for f in result.findings] == ["MT1"]
        assert result.checked_records == 1  # only the metering location was examined


class TestDQ016Addresses:
    def test_valid_addresses_have_no_finding(self) -> None:
        assert spots("DQ-016", chain()) == []

    @pytest.mark.parametrize("entity", ["business_partners", "connection_objects"])
    @pytest.mark.parametrize("field", ["street", "house_number", "postal_code", "city"])
    def test_each_empty_field_is_reported(self, entity: str, field: str) -> None:
        assert [f for _, f in spots("DQ-016", chain(**{entity: {field: None}}))] == [field]

    @pytest.mark.parametrize("value", ["1234", "123456", "2009A", "٢٠٠٩٥"])
    @pytest.mark.parametrize("country", ["DE", "de", None])
    def test_german_postal_code_needs_five_digits(self, value: str, country: str | None) -> None:
        data = chain(connection_objects={"postal_code": value, "country": country})
        assert spots("DQ-016", data) == [("CO1", "postal_code")]

    def test_foreign_postal_code_is_accepted(self) -> None:
        assert spots("DQ-016", chain(business_partners={"country": "NL", "postal_code": "1234 AB"})) == []

    def test_leading_zero_is_valid(self) -> None:
        assert spots("DQ-016", chain(business_partners={"postal_code": "01067"})) == []

    @pytest.mark.parametrize("value", ["Unbekannt", " XXX ", "n/a", "-"])
    def test_placeholder_in_street(self, value: str) -> None:
        assert spots("DQ-016", chain(connection_objects={"street": value})) == [("CO1", "street")]

    def test_placeholder_must_be_the_whole_value(self) -> None:
        assert spots("DQ-016", chain(connection_objects={"street": "Teststraße"})) == []

    def test_placeholder_list_is_configurable(self) -> None:
        data = chain(connection_objects={"city": "Nirgendwo"})
        assert spots("DQ-016", data, {"placeholders": ["nirgendwo"]}) == [("CO1", "city")]


class TestDQ017DeviceFields:
    def test_complete_device_has_no_finding(self) -> None:
        assert spots("DQ-017", chain()) == []

    def test_every_empty_field_is_reported(self) -> None:
        empty = dict.fromkeys(["serial_number", "device_type", "manufacturer", "register_count"])
        assert {f for _, f in spots("DQ-017", chain(devices=empty))} == set(empty)

    def test_zero_registers_is_a_value(self) -> None:
        assert spots("DQ-017", chain(devices={"register_count": 0})) == []

    def test_required_fields_are_configurable(self) -> None:
        data = chain(devices={"manufacturer": None})
        assert spots("DQ-017", data, {"required_fields": ["serial_number"]}) == []


def test_blank_placeholders_are_refused() -> None:
    with pytest.raises(ValidationError):
        AddressConfig(placeholders=["test", " "])
    assert AddressConfig(placeholders=[" test "]).placeholders == ["test"]
