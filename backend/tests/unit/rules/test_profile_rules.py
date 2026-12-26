"""DQ-020, DQ-021."""

from datetime import date, timedelta

from app.domain.enums import EntityType as E
from app.migration.builtin_profiles import BUILTIN_PROFILES
from app.schemas.profiles import ProfileConfig
from rule_helpers import AS_OF, chain, run_rule

TRANSFER = next(p.configuration for p in BUILTIN_PROFILES if p.code == "selected_master_data_transfer")


class TestDQ020RequiredByProfile:
    def test_complete_records_have_no_finding(self) -> None:
        assert run_rule("DQ-020", chain(), profile=TRANSFER).findings == ()

    def test_blank_required_field(self) -> None:
        [finding] = run_rule("DQ-020", chain(contract_accounts={"currency": " "}), profile=TRANSFER).findings
        assert (finding.entity_id, finding.field) == ("CA1", "currency")

    def test_fields_not_required_by_the_profile_are_ignored(self) -> None:
        data = chain(contract_accounts={"dunning_procedure": None})
        assert run_rule("DQ-020", data, profile=TRANSFER).findings == ()

    def test_fields_reported_by_other_rules_are_not_reported_twice(self) -> None:
        data = chain(
            business_partners={"partner_type": None, "street": None},
            contract_accounts={"partner_number": None},
            contracts={"valid_from": None, "account_number": None},
            devices={"serial_number": None},
            market_locations={"malo_id": None},
        )
        assert run_rule("DQ-020", data, profile=TRANSFER).findings == ()

    def test_country_is_not_covered_by_the_address_rule(self) -> None:
        data = chain(business_partners={"country": None}, connection_objects={"country": None})
        result = run_rule("DQ-020", data, profile=TRANSFER)
        assert [(f.entity_id, f.field) for f in result.findings] == [("BP1", "country"), ("CO1", "country")]

    def test_only_entity_types_with_fields_to_check_are_counted(self) -> None:
        profile = ProfileConfig(
            required_fields={E.PREMISE: ["connection_object_number"], E.CONTRACT_ACCOUNT: ["currency"]}
        )
        assert run_rule("DQ-020", chain(), profile=profile).checked_records == 1


class TestDQ021Age:
    PROFILE = ProfileConfig(max_record_age_days=30)

    def test_does_nothing_without_a_limit(self) -> None:
        result = run_rule("DQ-021", chain(contracts={"changed_on": None}))
        assert result.findings == ()
        assert result.checked_records == 0

    def test_limit_day_is_still_current(self) -> None:
        fresh = {E.CONTRACT: [{"contract_number": "C1", "changed_on": AS_OF - timedelta(days=30)}]}
        old = {E.CONTRACT: [{"contract_number": "C1", "changed_on": AS_OF - timedelta(days=31)}]}
        assert run_rule("DQ-021", fresh, profile=self.PROFILE).findings == ()
        [finding] = run_rule("DQ-021", old, profile=self.PROFILE).findings
        assert finding.field == "changed_on"
        assert finding.evidence["age_days"] == 31

    def test_blank_date_is_reported_and_future_date_is_not(self) -> None:
        rows = [
            {"contract_number": "C1", "changed_on": None},
            {"contract_number": "C2", "changed_on": date(2027, 1, 1)},
        ]
        result = run_rule("DQ-021", {E.CONTRACT: rows}, profile=self.PROFILE)
        assert [f.entity_id for f in result.findings] == ["C1"]

    def test_assignments_have_no_change_date_and_are_not_counted(self) -> None:
        assert run_rule("DQ-021", chain(), profile=self.PROFILE).checked_records == 11
