"""Duplicate detection: what is found, what must not be found, and how it is explained."""

from collections.abc import Sequence
from typing import Any

import pytest
from app.core.config import Settings
from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType as E
from app.domain.enums import MatchMethod
from app.duplicate_detection import semantic as semantic_module
from app.duplicate_detection.blocking import BlockingKind, candidate_pairs
from app.duplicate_detection.engine import DuplicateOptions, DuplicateResult, find_duplicates
from app.duplicate_detection.scoring import (
    PARTNER_WEIGHTS,
    FieldMatch,
    PreparedRecord,
    compare_partners,
    overall_score,
)
from app.duplicate_detection.semantic import SemanticMatcher, load_semantic_matcher
from app.quality.rules.uniqueness import DuplicateConfig
from app.schemas.issues import MatchComponent

BASE: dict[str, Any] = {
    "partner_type": "PERSON",
    "organization_name": None,
    "first_name": "Thomas",
    "last_name": "Müller",
    "street": "Hauptstraße",
    "house_number": "12",
    "postal_code": "20095",
    "city": "Musterstadt",
    "country": "DE",
    "email": None,
    "phone": None,
}
COMPANY = {"partner_type": "ORGANIZATION", "first_name": None, "last_name": None}
ELSEWHERE = {"street": "Am Deich", "house_number": "7", "postal_code": "80331", "city": "Fernstadt"}


def partners(*changes: dict[str, Any]) -> DatasetView:
    rows = [BASE | change | {"partner_number": f"BP{i}"} for i, change in enumerate(changes, start=1)]
    return DatasetView({E.BUSINESS_PARTNER: rows})


def buildings(*changes: dict[str, Any]) -> DatasetView:
    fields = ("street", "house_number", "postal_code", "city", "country")
    rows = [
        {f: BASE[f] for f in fields} | change | {"connection_object_number": f"CO{i}"}
        for i, change in enumerate(changes, start=1)
    ]
    return DatasetView({E.CONNECTION_OBJECT: rows})


def search(view: DatasetView, matcher: SemanticMatcher | None = None, **options: Any) -> DuplicateResult:
    return find_duplicates(view, DuplicateOptions(**options), semantic=matcher)


# --- business partners: positive ------------------------------------------------------------------


def test_identical_records_match_exactly() -> None:
    [pair] = search(partners({}, {})).pairs
    assert (pair.key_a, pair.key_b, pair.score, pair.method) == ("BP1", "BP2", 100.0, MatchMethod.EXACT)


def test_umlauts_and_street_abbreviation_match_after_normalisation() -> None:
    [pair] = search(partners({}, {"last_name": "MUELLER", "street": "Hauptstr."})).pairs
    assert (pair.score, pair.method) == (100.0, MatchMethod.NORMALIZED)


@pytest.mark.parametrize(
    "change",
    [
        {"last_name": "Müler"},
        {"last_name": "Mülller", "first_name": "Tomas"},
        {"first_name": "Thoams"},
        {"street": "Haupstraße"},
        {"postal_code": "20059"},
        {"house_number": None},
        {"house_number": "12a"},
        {"first_name": "T."},
        {"first_name": "Thomas Karl"},
    ],
)
def test_typing_errors_and_gaps_are_still_found(change: dict[str, Any]) -> None:
    [pair] = search(partners({}, change)).pairs
    assert pair.score >= 75


def test_moved_person_is_found_through_contact_data() -> None:
    contact = {"email": "t.mueller@example.org", "phone": "+49 40 123456"}
    [pair] = search(partners(contact, ELSEWHERE | {"email": contact["email"], "phone": "040 123456"})).pairs
    assert "gleiche E-Mail" in pair.blocking_keys
    assert "gleiches Telefon" in pair.blocking_keys


def test_company_with_differently_written_legal_form() -> None:
    [pair] = search(
        partners(
            COMPANY | {"organization_name": "Bäckerei Krume GmbH"},
            COMPANY | {"organization_name": "Baeckerei Krume G.m.b.H."},
        )
    ).pairs
    assert (pair.score, pair.method) == (100.0, MatchMethod.NORMALIZED)


# --- business partners: negative ------------------------------------------------------------------


@pytest.mark.parametrize("first_name", ["Sabine", "Tim", "Thomasina", "Theo"])
def test_members_of_one_household_are_not_duplicates(first_name: str) -> None:
    shared = {"phone": "040 123456", "email": "familie@example.org"}
    assert search(partners(shared, shared | {"first_name": first_name})).pairs == ()


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Martin", "Martina"),
        ("Christian", "Christina"),
        ("Lena", "Lea"),
        ("Timon", "Simon"),
        ("Alina", "Elina"),
        ("Livia", "Lilia"),
    ],
)
def test_similar_given_names_in_one_household_are_not_duplicates(a: str, b: str) -> None:
    assert search(partners({"first_name": a}, {"first_name": b})).pairs == ()


def test_namesakes_in_different_towns_are_not_duplicates() -> None:
    assert search(partners({}, ELSEWHERE)).pairs == ()
    different_contact = ELSEWHERE | {"email": "b@example.org", "phone": "089 7654321"}
    assert search(partners({"email": "a@example.org", "phone": "040 123456"}, different_contact)).pairs == ()


def test_namesakes_in_the_same_town_and_street_need_the_same_house() -> None:
    assert search(partners({}, {"house_number": "98"})).pairs == ()


def test_person_and_company_are_not_compared() -> None:
    assert search(partners({}, COMPANY | {"organization_name": "Thomas Müller"})).pairs == ()


@pytest.mark.parametrize("other", ["Filiale 2 Krume GmbH", "Metzgerei Krume GmbH"])
def test_different_companies_at_one_address(other: str) -> None:
    view = partners(
        COMPANY | {"organization_name": "Filiale 1 Krume GmbH"}, COMPANY | {"organization_name": other}
    )
    assert search(view).pairs == ()


def test_shared_placeholder_values_are_no_evidence() -> None:
    nothing = {"street": "unbekannt", "city": "unbekannt", "house_number": "-", "postal_code": None}
    assert search(partners(nothing, nothing)).pairs == ()


# --- connection objects ---------------------------------------------------------------------------


def test_same_building_written_differently() -> None:
    [pair] = search(buildings({}, {"street": "Hauptstr. 12", "house_number": None})).pairs
    assert pair.entity_type is E.CONNECTION_OBJECT
    assert pair.score == 100.0


@pytest.mark.parametrize(
    "change",
    [
        {"house_number": "14"},
        {"house_number": "12a"},
        {"street": "Hauptweg"},
        {"house_number": None},
        ELSEWHERE,
    ],
)
def test_other_buildings_are_not_reported(change: dict[str, Any]) -> None:
    assert search(buildings({}, change)).pairs == ()


def test_similar_street_names_are_different_streets() -> None:
    assert search(buildings({"street": "Bergstraße"}, {"street": "Burgstraße"})).pairs == ()


def test_connection_objects_can_be_switched_off() -> None:
    assert search(buildings({}, {}), include_connection_objects=False).pairs == ()


# --- explanation ----------------------------------------------------------------------------------


def test_components_explain_the_score() -> None:
    [pair] = search(partners({"email": "a@example.org"}, {"last_name": "Mueller"})).pairs
    parts = {c["field"]: MatchComponent.model_validate(c) for c in pair.components}
    assert (parts["last_name"].value_a, parts["last_name"].value_b) == ("Müller", "Mueller")
    assert parts["last_name"].label_de == "Nachname"
    assert parts["last_name"].matched
    assert parts["email"].similarity is None  # missing on one side
    assert not parts["email"].matched


def test_blocking_keys_never_contain_values() -> None:
    contact = {"email": "geheim@example.org", "phone": "040 123456"}
    [pair] = search(partners(contact, contact)).pairs
    assert not any("geheim" in key or "123456" in key or "20095" in key for key in pair.blocking_keys)


def test_score_is_the_weighted_mean_of_the_compared_fields() -> None:
    fields = {
        "last_name": FieldMatch(100.0),  # 28
        "first_name": FieldMatch(90.0),  # 22
        "street": FieldMatch(50.0),  # 14
        "email": FieldMatch(None),  # missing: weight 12 is left out
    }
    # (28*100 + 22*90 + 14*50) / (28 + 22 + 14) = 5480 / 64 = 85.625
    assert overall_score(fields, PARTNER_WEIGHTS) == 85.6


def test_comparison_is_symmetric() -> None:
    a = PreparedRecord(E.BUSINESS_PARTNER, BASE | {"partner_number": "1", "last_name": "Schmidt"})
    b = PreparedRecord(E.BUSINESS_PARTNER, BASE | {"partner_number": "2", "last_name": "Schmitt"})
    options = {"name_threshold": 85.0, "street_threshold": 85.0}
    assert compare_partners(a, b, **options) == compare_partners(b, a, **options)


def test_result_does_not_depend_on_the_input_order() -> None:
    rows = [BASE | {"partner_number": f"BP{i}"} for i in range(5)]
    forward = search(DatasetView({E.BUSINESS_PARTNER: rows}))
    backward = search(DatasetView({E.BUSINESS_PARTNER: rows[::-1]}))
    assert forward == backward
    assert len(forward.pairs) == 10
    assert all(p.key_a < p.key_b for p in forward.pairs)


# --- blocking limits ------------------------------------------------------------------------------

SAME = BlockingKind[str]("gleich", key=lambda s: s[0], refine=lambda s: s[1])


def _block(items: Sequence[str], block: int = 3, pairs: int = 100) -> Any:
    return candidate_pairs(items, [SAME], max_block_size=block, max_pairs=pairs, group_de="Test")


def test_only_records_with_a_common_key_are_compared() -> None:
    result = _block(["ax", "ay", "bx"])
    assert set(result.pairs) == {(0, 1)}
    assert result.notes == ()


def test_oversized_block_is_divided_and_reported() -> None:
    result = _block(["ax", "ax", "ay", "ay"])
    assert set(result.pairs) == {(0, 1), (2, 3)}
    assert "1 Vergleichsgruppe(n)" in result.notes[0]
    assert "unterteilt" in result.notes[0]


def test_block_that_cannot_be_divided_is_skipped_and_reported() -> None:
    result = _block(["ax"] * 4)
    assert result.pairs == {}
    assert "4 Datensätzen blieben zu groß und wurden nicht verglichen" in result.notes[1]


def test_total_number_of_pairs_is_limited_and_reported() -> None:
    result = _block(["ax", "ax", "ax"], pairs=2)
    assert len(result.pairs) == 2
    assert "Obergrenze von 2 Vergleichspaaren" in result.notes[0]
    assert "1 weitere Vergleiche" in result.notes[0]


def test_notes_reach_the_result_and_contain_no_values() -> None:
    result = search(partners(*[{} for _ in range(5)]), max_block_size=3)
    assert result.pairs == ()
    assert result.notes
    assert not any("Müller" in note or "mueller" in note for note in result.notes)


# --- semantic comparison --------------------------------------------------------------------------


class FixedMatcher:
    def __init__(self, similarity: float) -> None:
        self.similarity = similarity
        self.pairs: list[tuple[str, str]] = []

    def similarities(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        self.pairs += pairs
        return [self.similarity] * len(pairs)


NAMES = (
    COMPANY | {"organization_name": "Autohaus Nord GmbH"},
    COMPANY | {"organization_name": "KFZ-Handel Norden GmbH"},
)


def test_semantic_comparison_decides_only_about_company_names() -> None:
    matcher = FixedMatcher(91.0)
    [pair] = search(partners(*NAMES), matcher).pairs
    assert pair.method is MatchMethod.SEMANTIC
    assert search(partners(*NAMES), FixedMatcher(60.0)).pairs == ()
    assert search(partners(*NAMES)).pairs == ()
    household = FixedMatcher(100.0)
    assert search(partners({}, {"first_name": "Sabine"}), household).pairs == ()
    assert household.pairs == []


def test_semantic_matcher_is_off_by_default() -> None:
    assert load_semantic_matcher(Settings(semantic_matching_enabled=False)) == (None, None)


@pytest.mark.parametrize(
    ("error", "text"), [(ImportError("x"), "sentence-transformers"), (OSError("x"), "nicht geladen")]
)
def test_missing_package_or_model_gives_a_note(
    monkeypatch: pytest.MonkeyPatch, error: Exception, text: str
) -> None:
    def fail(_: str) -> None:
        raise error

    monkeypatch.setattr(semantic_module, "SentenceTransformerMatcher", fail)
    matcher, note = load_semantic_matcher(Settings(semantic_matching_enabled=True))
    assert matcher is None
    assert note is not None
    assert text in note


def test_rule_configuration_and_options_have_the_same_fields_and_defaults() -> None:
    assert DuplicateConfig().options() == DuplicateOptions()
