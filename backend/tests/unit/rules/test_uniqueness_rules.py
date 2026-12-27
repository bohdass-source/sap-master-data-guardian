"""DQ-002, DQ-013."""

from datetime import date

from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType as E
from app.domain.enums import MatchMethod
from app.duplicate_detection.engine import DuplicateOptions, find_duplicates
from app.quality.types import DuplicatePair
from rule_helpers import Data, another, chain, person, run_rule, spots


class TestDQ002PossibleDuplicates:
    def test_reports_the_pair_on_the_smaller_key_without_values(self) -> None:
        data = {E.BUSINESS_PARTNER: [person("BP2", last_name="Mueller"), person("BP1")]}
        pairs = find_duplicates(DatasetView(data), DuplicateOptions()).pairs
        [finding] = run_rule("DQ-002", data, duplicates=pairs).findings
        assert (finding.entity_id, finding.field, finding.discriminator) == ("BP1", None, "BP2")
        assert "möglich" in finding.description
        assert finding.evidence["other_record"] == "BP2"
        assert finding.evidence["score"] == 100.0
        assert finding.evidence["similarities"]["last_name"] == 100.0
        assert "phone" not in finding.evidence["matching_fields"]
        assert "ueller" not in f"{finding.description}{finding.evidence}"

    def test_no_pairs_no_findings(self) -> None:
        assert run_rule("DQ-002", chain()).findings == ()

    def test_address_pairs_are_candidates_but_not_findings(self) -> None:
        pair = DuplicatePair(E.CONNECTION_OBJECT, "CO1", "CO2", 100.0, MatchMethod.EXACT, (), ())
        assert run_rule("DQ-002", chain(), duplicates=[pair]).findings == ()

    def test_one_record_in_two_pairs_gives_two_findings(self) -> None:
        pairs = [
            DuplicatePair(E.BUSINESS_PARTNER, "BP1", other, 90.0, MatchMethod.FUZZY, (), ())
            for other in ("BP2", "BP3")
        ]
        assert len(run_rule("DQ-002", chain(), duplicates=pairs).findings) == 2


class TestDQ013MaloUniqueness:
    @staticmethod
    def _twin(**changes: object) -> Data:
        data = chain()
        another(data, E.MARKET_LOCATION, malo_key="ML2", **changes)
        return data

    def test_different_ids_have_no_finding(self) -> None:
        assert spots("DQ-013", self._twin(malo_id="12345678902")) == []

    def test_same_id_is_reported_on_all_but_the_smallest_key(self) -> None:
        data = self._twin()
        another(data, E.MARKET_LOCATION, malo_key="ML0")
        assert spots("DQ-013", data) == [("ML1", "malo_id"), ("ML2", "malo_id")]

    def test_malformed_ids_are_left_to_dq012(self) -> None:
        data = self._twin(malo_id="123")
        data[E.MARKET_LOCATION][0]["malo_id"] = "123"
        assert spots("DQ-013", data) == []

    def test_an_id_is_not_reused_in_a_later_period(self) -> None:
        data = self._twin(valid_from=date(2023, 1, 1))
        data[E.MARKET_LOCATION][0]["valid_to"] = date(2022, 12, 31)
        assert spots("DQ-013", data) == [("ML2", "malo_id")]
        assert spots("DQ-013", data, {"only_overlapping_validity": True}) == []

    def test_one_shared_day_is_an_overlap(self) -> None:
        data = self._twin(valid_from=date(2022, 12, 31))
        data[E.MARKET_LOCATION][0]["valid_to"] = date(2022, 12, 31)
        assert spots("DQ-013", data, {"only_overlapping_validity": True}) == [("ML2", "malo_id")]

    def test_scope_division_separates_electricity_and_gas(self) -> None:
        data = self._twin(division="GAS")
        assert spots("DQ-013", data) == [("ML2", "malo_id")]
        assert spots("DQ-013", data, {"scope": "division"}) == []
