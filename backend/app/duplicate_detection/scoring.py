"""Explainable similarity of two records.

Each field is compared in three steps: equal as typed (exact), equal after normalisation
(normalized), otherwise RapidFuzz (fuzzy). The overall score is the weighted mean of the field
similarities over the fields that are filled in BOTH records:

    score = sum(weight_i * similarity_i) / sum(weight_i)

The score orders candidates; it is not a probability. High similarity alone is not enough: the
name must match AND the address, e-mail or phone must match too. This keeps members of one
household (different given names) and namesakes in different towns out.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from rapidfuzz import fuzz
from rapidfuzz.distance import OSA

from app.domain.catalog import CATALOG
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, MatchMethod
from app.duplicate_detection.given_names import are_different_names, spelling_key
from app.duplicate_detection.normalize import (
    cologne_phonetics,
    is_placeholder,
    normalize_address,
    normalize_email,
    normalize_phone,
    normalize_postal_code,
    normalize_text,
    split_legal_form,
    split_street_type,
)

Record = Mapping[str, Any]

PARTNER_WEIGHTS: Mapping[str, float] = {
    "organization_name": 50,  # organisations only
    "first_name": 22,  # persons only
    "last_name": 28,  # persons only
    "street": 14,
    "house_number": 6,
    "postal_code": 6,
    "city": 4,
    "email": 12,
    "phone": 8,
}
ADDRESS_WEIGHTS: Mapping[str, float] = {"street": 40, "house_number": 25, "postal_code": 20, "city": 15}

CITY_THRESHOLD = 85.0
SAME_NUMBER_OTHER_SUFFIX = 80.0  # house numbers "12" and "12a"

_METHOD_ORDER = (MatchMethod.EXACT, MatchMethod.NORMALIZED, MatchMethod.FUZZY, MatchMethod.SEMANTIC)


@dataclass(frozen=True, slots=True)
class FieldMatch:
    similarity: float | None  # None: at least one value is missing
    method: MatchMethod | None = None
    matched: bool = False


MISSING = FieldMatch(None)


@dataclass(frozen=True)
class PreparedRecord:
    """A record with its normalised comparison values, computed once per record."""

    entity_type: EntityType
    raw: Record

    @property
    def key(self) -> str:
        return str(self.raw[CATALOG[self.entity_type].key])

    def _value(self, field: str) -> Any:
        value = self.raw.get(field)
        return None if is_blank(value) or is_placeholder(value) else value

    @cached_property
    def first_name(self) -> str:
        return normalize_text(self._value("first_name"))

    @cached_property
    def last_name(self) -> str:
        return normalize_text(self._value("last_name"))

    @cached_property
    def organization(self) -> tuple[str, str]:
        return split_legal_form(self._value("organization_name"))

    @cached_property
    def address(self) -> tuple[str, str]:
        return normalize_address(self._value("street"), self._value("house_number"))

    @cached_property
    def postal_code(self) -> str:
        return normalize_postal_code(self._value("postal_code"))

    @cached_property
    def city(self) -> str:
        return normalize_text(self._value("city"))

    @cached_property
    def email(self) -> str:
        return normalize_email(self._value("email"))

    @cached_property
    def phone(self) -> str:
        return normalize_phone(self._value("phone"))

    @cached_property
    def is_organization(self) -> bool:
        """By partner type; when that is missing, by the name that is filled."""
        partner_type = self.raw.get("partner_type")
        if is_blank(partner_type):
            return bool(self.organization[0]) and not self.last_name
        return bool(partner_type == "ORGANIZATION")

    @cached_property
    def name_phonetics(self) -> str:
        return cologne_phonetics(self.organization[0] if self.is_organization else self.last_name)

    @cached_property
    def street_phonetics(self) -> str:
        return cologne_phonetics(self.address[0])

    def normalized(self, field: str) -> str:
        """Comparison value of one catalogue field."""
        match field:
            case "organization_name":
                return " ".join(filter(None, self.organization))
            case "street":
                return self.address[0]
            case "house_number":
                return self.address[1]
            case _:
                return str(getattr(self, field))


def compare_partners(
    a: PreparedRecord, b: PreparedRecord, *, name_threshold: float, street_threshold: float
) -> dict[str, FieldMatch] | None:
    """Field by field result, or None when the names cannot be compared at all."""
    if a.is_organization != b.is_organization:
        return None
    names: dict[str, FieldMatch] = {}
    if a.is_organization:
        names["organization_name"] = _compare(a, b, "organization_name", _organization_ratio, name_threshold)
    else:
        first = _compare(a, b, "first_name", _given_name_ratio, name_threshold)
        if first.matched and are_different_names(a.first_name, b.first_name):
            first = FieldMatch(first.similarity, first.method, matched=False)
        names["first_name"] = first
        names["last_name"] = _compare(a, b, "last_name", _surname_ratio, name_threshold)
    return names | {
        **compare_addresses(a, b, street_threshold=street_threshold),
        # Contact data must be equal: anna@example.org and hanna@example.org are not the same person.
        "email": _compare(a, b, "email", fuzz.ratio, 100),
        "phone": _compare(a, b, "phone", fuzz.ratio, 100),
    }


def compare_addresses(
    a: PreparedRecord, b: PreparedRecord, *, street_threshold: float
) -> dict[str, FieldMatch]:
    return {
        "street": _compare(a, b, "street", _street_ratio, street_threshold),
        "house_number": _compare(a, b, "house_number", _house_number_similarity, SAME_NUMBER_OTHER_SUFFIX),
        "postal_code": _compare(a, b, "postal_code", fuzz.ratio, 100),
        "city": _compare(a, b, "city", fuzz.ratio, CITY_THRESHOLD),
    }


def names_match(fields: Mapping[str, FieldMatch]) -> bool:
    names = [fields[f] for f in ("organization_name", "first_name", "last_name") if f in fields]
    return all(m.matched for m in names)


def address_matches(fields: Mapping[str, FieldMatch]) -> bool:
    """Same street and town; the house number must not contradict but may be missing."""
    house = fields["house_number"]
    return (
        fields["street"].matched
        and (house.matched or house.similarity is None)
        and (fields["postal_code"].matched or fields["city"].matched)
    )


def contact_matches(fields: Mapping[str, FieldMatch]) -> bool:
    return fields["email"].matched or fields["phone"].matched


def is_same_building(fields: Mapping[str, FieldMatch]) -> bool:
    """Stricter than `address_matches`: neighbouring buildings are separate connection objects."""
    postal, city = fields["postal_code"], fields["city"]
    one_digit_off = city.matched and (postal.similarity is None or postal.similarity >= 80)
    return (
        fields["street"].matched
        and fields["house_number"].similarity == 100
        and (postal.matched or one_digit_off)
    )


def overall_score(fields: Mapping[str, FieldMatch], weights: Mapping[str, float]) -> float:
    compared = [(weights[name], m.similarity) for name, m in fields.items() if m.similarity is not None]
    total = sum(weight for weight, _ in compared)
    return round(sum(w * s for w, s in compared) / total, 1) if total else 0.0


def overall_method(fields: Mapping[str, FieldMatch]) -> MatchMethod:
    """The weakest method among the matched fields."""
    used = [m.method for m in fields.values() if m.matched and m.method]
    return max(used, key=_METHOD_ORDER.index, default=MatchMethod.FUZZY)


def components(
    a: PreparedRecord, b: PreparedRecord, fields: Mapping[str, FieldMatch]
) -> tuple[dict[str, Any], ...]:
    """Shape of app.schemas.issues.MatchComponent. Contains the raw values of both records."""
    definition = CATALOG[a.entity_type]
    return tuple(
        {
            "field": name,
            "label_de": definition.field(name).label_de,
            "value_a": _text(a.raw.get(name)),
            "value_b": _text(b.raw.get(name)),
            "similarity": match.similarity,
            "matched": match.matched,
        }
        for name, match in fields.items()
    )


def _text(value: Any) -> str | None:
    return None if is_blank(value) else str(value)


def _compare(
    a: PreparedRecord,
    b: PreparedRecord,
    field: str,
    fuzzy: Callable[[str, str], float],
    threshold: float,
) -> FieldMatch:
    left, right = a.normalized(field), b.normalized(field)
    if not left or not right:
        return MISSING
    if left == right:
        same = _text(a.raw.get(field)) == _text(b.raw.get(field))
        return FieldMatch(100.0, MatchMethod.EXACT if same else MatchMethod.NORMALIZED, matched=True)
    similarity = round(fuzzy(left, right), 1)
    return FieldMatch(similarity, MatchMethod.FUZZY, matched=similarity >= threshold)


def _numbers(text: str) -> Sequence[str]:
    return sorted(word for word in text.split() if word.isdigit())


def _surname_ratio(a: str, b: str) -> float:
    ratio = fuzz.ratio(a, b)
    # One typing error weighs too much in a short word.
    if min(len(a), len(b)) >= 5 and OSA.distance(a, b) == 1:
        return max(ratio, 88.0)
    # Meyer/Maier: sounds the same, but shares few letters.
    if ratio >= 60 and cologne_phonetics(a) == cologne_phonetics(b):
        return max(ratio, 88.0)
    return ratio


def _given_name_ratio(a: str, b: str) -> float:
    if spelling_key(a) == spelling_key(b):
        return 95.0  # Stephan/Stefan
    words_a, words_b = a.split(), b.split()
    if set(words_a) <= set(words_b) or set(words_b) <= set(words_a):
        return 90.0  # "Anna" and "Anna Maria"
    if min(len(a), len(b)) == 1 and a[0] == b[0]:
        return 85.0  # initial only
    ratio = fuzz.ratio(a, b)
    # Swapped letters are a typing error (Thoams). A different letter in a short name is not treated
    # like that: Timon and Simon are usually two people in one household.
    if len(a) >= 5 and sorted(a) == sorted(b) and OSA.distance(a, b) == 1:
        return max(ratio, 88.0)
    return ratio


def _organization_ratio(a: str, b: str) -> float:
    core_a, form_a = split_legal_form(a)
    core_b, form_b = split_legal_form(b)
    if _numbers(core_a) != _numbers(core_b):
        return min(fuzz.ratio(core_a, core_b), 70.0)  # branch 1 and branch 2
    ratio = max(fuzz.ratio(core_a, core_b), fuzz.token_sort_ratio(core_a, core_b))
    if form_a == form_b:
        return ratio
    # A missing legal form is common, two different ones usually mean two companies.
    return max(ratio - (10.0 if form_a and form_b else 5.0), 0.0)


def _street_ratio(a: str, b: str) -> float:
    if _numbers(a) != _numbers(b):
        return min(fuzz.ratio(a, b), 70.0)
    name_a, type_a = split_street_type(a)
    name_b, type_b = split_street_type(b)
    if type_a and type_b:
        # Without the common ending: "Bergstraße" and "Burgstraße" are different streets.
        ratio = fuzz.ratio(name_a, name_b)
        return ratio if type_a == type_b else min(ratio, 70.0)
    return fuzz.ratio(a, b)


def _house_number_similarity(a: str, b: str) -> float:
    digits_a = a.rstrip("abcdefghijklmnopqrstuvwxyz")
    digits_b = b.rstrip("abcdefghijklmnopqrstuvwxyz")
    return SAME_NUMBER_OTHER_SUFFIX if digits_a and digits_a == digits_b else 0.0
