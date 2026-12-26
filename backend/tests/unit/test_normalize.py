import pytest
from app.duplicate_detection.given_names import are_different_names
from app.duplicate_detection.normalize import (
    cologne_phonetics,
    is_placeholder,
    normalize_address,
    normalize_email,
    normalize_phone,
    normalize_postal_code,
    normalize_street,
    normalize_text,
    split_legal_form,
    split_street_type,
)


@pytest.mark.parametrize("value", ["Müller", "MÜLLER", "Mueller", "Mu\u0308ller", " müller. "])
def test_umlauts_case_and_composition_are_unified(value: str) -> None:
    assert normalize_text(value) == "mueller"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Weißbrot", "weissbrot"),
        ("Yıldız", "yildiz"),
        ("Hans-Peter  O'Neil", "hans peter o neil"),
        (None, ""),
    ],
)
def test_other_characters(value: str | None, expected: str) -> None:
    assert normalize_text(value) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Müller Bau GmbH & Co. KG", ("mueller bau", "gmbh co kg")),
        ("Müller Bau GmbH und Co KG", ("mueller bau", "gmbh co kg")),
        ("Müller Bau, G.m.b.H.", ("mueller bau", "gmbh")),
        ("Müller Bau Gesellschaft mit beschränkter Haftung", ("mueller bau", "gmbh")),
        ("Ruderclub Nord e. V.", ("ruderclub nord", "ev")),
        ("Neustart UG (haftungsbeschränkt)", ("neustart", "ug")),
        ("Montag", ("montag", "")),  # does not end with the word "ag"
        ("GmbH", ("gmbh", "")),  # a legal form alone is kept as the name
    ],
)
def test_legal_form_is_split_off(name: str, expected: tuple[str, str]) -> None:
    assert split_legal_form(name) == expected


@pytest.mark.parametrize("street", ["Hauptstraße", "Hauptstr.", "Haupt-Str.", "HAUPTSTRASSE", "Haupt Straße"])
def test_street_abbreviations(street: str) -> None:
    assert normalize_street(street) == "hauptstrasse"


def test_street_type_is_separated() -> None:
    assert split_street_type(normalize_street("Lange Str.")) == ("lange", "strasse")
    assert split_street_type(normalize_street("Marktpl.")) == ("markt", "platz")
    assert split_street_type(normalize_street("Am Hang")) == ("am hang", "")


def test_house_number_in_the_street_field() -> None:
    assert normalize_address("Hauptstr. 12 a", None) == ("hauptstrasse", "12a")
    assert normalize_address("Hauptstr.", "012 A") == ("hauptstrasse", "12a")
    assert normalize_address("Straße des 17. Juni", None) == ("strasse des 17 juni", "")


@pytest.mark.parametrize("phone", ["+49 (0)40 12 34-56", "0049 40 123456", "040/123456", "+49 40 123456"])
def test_phone_formats(phone: str) -> None:
    assert normalize_phone(phone) == "040123456"


def test_contact_data_that_identifies_nobody() -> None:
    assert normalize_phone("110") == ""
    assert normalize_phone(None) == ""
    assert normalize_email("keine") == ""
    assert normalize_email(" Info@Example.ORG ") == "info@example.org"


def test_postal_code_keeps_leading_zero() -> None:
    assert normalize_postal_code("D-01067") == normalize_postal_code("01067") == "01067"


def test_placeholders() -> None:
    assert is_placeholder(" Unbekannt ")
    assert not is_placeholder("Unbekannter Weg")
    assert not is_placeholder(None)


@pytest.mark.parametrize(
    ("word", "code"),
    [
        ("Müllerlüdenscheidt", "65752682"),
        ("Breschnew", "17863"),
        ("Wikipedia", "3412"),
        ("Maier", "67"),
        ("Meyer", "67"),
        ("Philipp", "351"),
        ("Xaver", "4837"),
        ("Claussen", "4586"),
    ],
)
def test_cologne_phonetics_reference_values(word: str, code: str) -> None:
    assert cologne_phonetics(word) == code


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("martin", "martina"),
        ("christian", "christina"),
        ("tim", "tom"),
        ("lena", "lea"),
        ("anna", "anne"),
        ("xarina", "xarine"),  # both unknown, only the ending differs
    ],
)
def test_similar_names_of_different_people(a: str, b: str) -> None:
    assert are_different_names(a, b)
    assert are_different_names(b, a)


@pytest.mark.parametrize(
    ("a", "b"), [("stefan", "stephan"), ("carsten", "karsten"), ("thomas", "thoma"), ("andreas", "anderas")]
)
def test_spelling_variants_and_typing_errors_of_one_name(a: str, b: str) -> None:
    assert not are_different_names(a, b)
