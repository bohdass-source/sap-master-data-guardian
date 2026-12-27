"""Entity detection, column mapping and row validation. Pure functions without database access.

A row is rejected only when its value cannot be stored faithfully (wrong type, too long, no or
repeated key). Missing values and broken references are accepted: finding them is the job of the
quality rules. Error messages name the field but never repeat a value.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache, lru_cache
from typing import Any

from app.domain.catalog import CATALOG, EntityDef, FieldDef, FieldType, pii_fields
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, PartnerType, RowStatus

type Raw = Mapping[str, Any]
type Mapped = dict[str, str | None]  # target field -> source column
type RowErrorDict = dict[str, str | None]  # shape: app.schemas.datasets.RowError
type FileErrorDict = dict[str, str]  # shape: app.schemas.datasets.FileIssue

MAX_INTEGER = 2_147_483_647  # PostgreSQL integer

# Set while parsing and independent of the mapping; everything else is recalculated.
PARSE_ERROR_CODES = frozenset(
    {"unreadable", "empty", "too_many_columns", "duplicate_header", "formula_without_value"}
)
# Shown to the user, but does not prevent the commit of the other tables.
NON_BLOCKING_CODES = frozenset({"sheet_ignored", "source_empty"})

_TRANSCRIPTION = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_EXCEL_ERRORS = frozenset({"#REF!", "#N/A", "#VALUE!", "#NAME?", "#DIV/0!", "#NULL!", "#NUM!"})
_ENUM_SYNONYMS = {"organisation": PartnerType.ORGANIZATION.value}
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[T ]00:00(?::00(?:\.0+)?)?)?", re.ASCII)
_GERMAN_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})(?: 00:00(?::00)?)?", re.ASCII)
_NO_DATE = frozenset({"00.00.0000", "0000-00-00"})  # initial date in SAP exports
_OPEN_END = date(9999, 12, 31)  # how SAP exports write "no end date"


# --- names --------------------------------------------------------------------------------


@lru_cache(maxsize=4096)  # bounded: column names come from uploads
def normalize_name(text: str) -> str:
    """Compare names without regard to case, umlaut spelling and separators."""
    folded = unicodedata.normalize("NFC", text).casefold().translate(_TRANSCRIPTION)
    decomposed = unicodedata.normalize("NFKD", folded)
    return "".join(c for c in decomposed if c.isascii() and c.isalnum())


@cache
def _entity_names(entity_type: EntityType) -> frozenset[str]:
    """Technical name and German labels, also without a remark in brackets and split at '/'."""
    definition = CATALOG[entity_type]
    names = {entity_type.value, entity_type.value.removesuffix("s")}
    for label in (definition.label_de, definition.label_de_plural):
        short = re.sub(r"\(.*?\)", "", label)
        names |= {label, label.replace("/", "-")[:31], short}
        if " / " in short:
            names |= set(short.split(" / "))
    return frozenset(n for n in map(normalize_name, names) if n)


def detect_entity_type(hint: str, columns: Sequence[str]) -> EntityType | None:
    """Recognise the entity type by sheet or file name, otherwise by the column names."""
    wanted = normalize_name(hint)
    matches = [
        (wanted == name, len(name), entity_type)
        for entity_type in EntityType
        for name in _entity_names(entity_type)
        if name == wanted or (len(name) >= 5 and name in wanted)
    ]
    if matches:
        # The longest name wins: "vertragskonten" also contains "vertrag".
        exact, length, best = max(matches, key=lambda m: m[:2])
        unique = len({m[2] for m in matches if m[:2] == (exact, length)}) == 1
        # The columns decide when the name is ambiguous or does not fit to the key column.
        if unique and suggest_mapping(best, columns)[CATALOG[best].key]:
            return best
        return _detect_by_columns(columns) or (best if unique else None)
    return _detect_by_columns(columns)


def _detect_by_columns(columns: Sequence[str]) -> EntityType | None:
    if not columns:
        return None
    scores = []
    for entity_type, definition in CATALOG.items():
        mapping = suggest_mapping(entity_type, columns)
        used = sum(1 for source in mapping.values() if source)
        if mapping[definition.key] and used >= 2 and used / len(columns) >= 0.5:
            scores.append((used, entity_type))
    scores.sort(key=lambda s: -s[0])
    if not scores or (len(scores) > 1 and scores[0][0] == scores[1][0]):
        return None
    return scores[0][1]


@cache
def _column_names() -> tuple[frozenset[str], frozenset[str]]:
    """Every name that the header recognition knows: fields with and without personal data."""
    names: tuple[set[str], set[str]] = (set(), set())
    for entity_type, definition in CATALOG.items():
        personal = pii_fields(entity_type)
        for field in definition.fields:
            known = map(normalize_name, (field.name, field.label_de, *field.aliases))
            names[field.name not in personal].update(known)
    return frozenset(names[0]), frozenset(names[1])


def is_personal_column(column: str) -> bool | None:
    """Whether the name of a source column stands for personal data; None if the name is unknown."""
    personal, harmless = _column_names()
    name = normalize_name(column)
    return True if name in personal else False if name in harmless else None


def suggest_mapping(entity_type: EntityType, columns: Sequence[str]) -> Mapped:
    """Best column for each field: technical name first, then label, then alias."""
    definition = CATALOG[entity_type]
    available: dict[str, str] = {}
    for column in columns:
        available.setdefault(normalize_name(column), column)
    mapping: Mapped = dict.fromkeys(definition.field_names)
    levels = (lambda f: (f.name,), lambda f: (f.label_de,), lambda f: f.aliases)
    for names_of in levels:
        for field in definition.fields:
            if mapping[field.name] is None:
                found = next((n for n in map(normalize_name, names_of(field)) if n in available), None)
                if found is not None:
                    mapping[field.name] = available.pop(found)
    return mapping


# --- values -------------------------------------------------------------------------------


class _InvalidValue(Exception):
    def __init__(self, code: str, message_de: str) -> None:
        super().__init__(code)
        self.code = code
        self.message_de = message_de


def to_raw(value: Any) -> str | None:
    """Text form of a typed adapter value for the staging table."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value).lower()
    return value.isoformat() if isinstance(value, date) else str(value)


def _parse_date(text: str) -> date | None:
    if text in _NO_DATE:
        return None
    if match := _ISO_DATE.fullmatch(text):
        year, month, day = map(int, match.groups())
    elif match := _GERMAN_DATE.fullmatch(text):
        day, month, year = map(int, match.groups())
    else:
        raise _InvalidValue("invalid_date", "Kein gültiges Datum (erwartet TT.MM.JJJJ oder JJJJ-MM-TT).")
    try:
        return date(year, month, day)
    except ValueError:
        raise _InvalidValue("invalid_date", "Dieses Datum gibt es im Kalender nicht.") from None


def _parse_integer(text: str) -> int:
    if not re.fullmatch(r"\d{1,10}", text, re.ASCII) or int(text) > MAX_INTEGER:
        raise _InvalidValue("invalid_integer", "Keine gültige ganze Zahl.")
    return int(text)


def _parse_enum(field: FieldDef, text: str) -> str:
    folded = text.casefold()
    for allowed in field.enum_values:
        if folded == allowed.casefold():
            return allowed
    synonym = _ENUM_SYNONYMS.get(folded)
    if synonym in field.enum_values:
        return str(synonym)
    raise _InvalidValue("invalid_value", f"Nicht erlaubter Wert (erlaubt: {', '.join(field.enum_values)}).")


def _parse_text(field: FieldDef, text: str) -> str:
    if len(text) > field.max_length:
        raise _InvalidValue("too_long", f"Der Wert ist länger als {field.max_length} Zeichen.")
    return text


def convert(field: FieldDef, value: Any) -> Any:
    """Typed value of one field; blank becomes None."""
    if is_blank(value):
        return None
    text = unicodedata.normalize("NFC", re.sub(r"[\t\r\n]+", " ", str(value))).strip()
    if any(unicodedata.category(c) == "Cc" for c in text):
        raise _InvalidValue("control_characters", "Der Wert enthält nicht erlaubte Steuerzeichen.")
    if text in _EXCEL_ERRORS:
        raise _InvalidValue(
            "spreadsheet_error", "Die Zelle enthält einen Fehlerwert der Tabellenkalkulation."
        )
    if field.type is FieldType.DATE:
        parsed = _parse_date(text)
        return None if field.name == "valid_to" and parsed == _OPEN_END else parsed
    if field.type is FieldType.INTEGER:
        return _parse_integer(text)
    if field.type is FieldType.ENUM:
        return _parse_enum(field, text)
    return _parse_text(field, text)


# --- rows ---------------------------------------------------------------------------------

KEY_ERROR_CODES = frozenset({"key_missing", "duplicate_key"})  # the value itself fits the field


@dataclass(frozen=True, slots=True)
class RowResult:
    values: dict[str, Any] | None  # None when rejected
    errors: list[RowErrorDict]

    @property
    def status(self) -> RowStatus:
        return RowStatus.REJECTED if self.errors else RowStatus.VALID


def has_wrong_shape(raw: Raw, columns: Sequence[str]) -> bool:
    """The row had more or fewer cells than the header, so its values may be shifted."""
    return raw.keys() != set(columns)


def normalize_row(entity: EntityDef, mapping: Mapping[str, str | None], raw: Raw) -> RowResult:
    values: dict[str, Any] = {}
    errors: list[RowErrorDict] = []
    for field in entity.fields:
        source = mapping.get(field.name)
        try:
            values[field.name] = convert(field, raw.get(source)) if source else None
        except _InvalidValue as exc:
            errors.append(_row_error(field, exc.code, exc.message_de))
            continue
        if field.name == entity.key and values[field.name] is None:
            errors.append(_row_error(field, "key_missing", "Der Schlüssel fehlt."))
    return RowResult(None if errors else values, errors)


def _row_error(field: FieldDef, code: str, message: str) -> RowErrorDict:
    return {"field": field.name, "code": code, "message_de": f"{field.label_de}: {message}"}


def validate_rows(
    entity_type: EntityType | None,
    mapping: Mapping[str, str | None],
    columns: Sequence[str],
    rows: Iterable[tuple[int, Raw]],
) -> Iterator[RowResult]:
    """Validate rows in file order. The first valid row with a key wins, later ones are rejected."""
    entity = CATALOG[entity_type] if entity_type else None
    first_seen: dict[str, int] = {}
    for number, raw in rows:
        if entity is None:
            yield _rejected(
                None, "entity_unknown", "Die Stammdatenart der Tabelle ist noch nicht festgelegt."
            )
            continue
        if has_wrong_shape(raw, columns):
            yield _rejected(None, "column_count", "Die Anzahl der Werte passt nicht zur Kopfzeile.")
            continue
        result = normalize_row(entity, mapping, raw)
        if result.values is not None:
            seen_in = first_seen.setdefault(result.values[entity.key], number)
            if seen_in != number:
                field = entity.field(entity.key)
                message = f"Der Schlüssel kommt mehrfach vor (zuerst in Zeile {seen_in})."
                result = RowResult(None, [_row_error(field, "duplicate_key", message)])
        yield result


def _rejected(field: str | None, code: str, message: str) -> RowResult:
    return RowResult(None, [{"field": field, "code": code, "message_de": message}])


# --- file-level checks --------------------------------------------------------------------


def file_issues(
    entity_type: EntityType | None,
    mapping: Mapping[str, str | None],
    *,
    row_count: int,
    valid_count: int,
    optional: bool = False,
    may_be_empty: bool = False,
) -> list[FileErrorDict]:
    """Problems of one table that follow from its entity type and mapping.

    `optional`: an unknown sheet next to recognised ones, for example a cover sheet.
    `may_be_empty`: a source system without records of this type, next to tables with records.
    """
    if entity_type is None:
        if optional:
            return [
                _issue(
                    "sheet_ignored",
                    "Keine Stammdatenart erkannt. Diese Tabelle wird nicht übernommen, solange keine "
                    "Stammdatenart gewählt ist.",
                )
            ]
        return [_issue("entity_unknown", "Die Stammdatenart wurde nicht erkannt. Bitte auswählen.")]
    if row_count == 0 and may_be_empty:
        return [
            _issue(
                "source_empty",
                "Die Quelle liefert keine Datensätze dieser Art. Bereits vorhandene bleiben unverändert.",
            )
        ]
    if row_count == 0:
        return [_issue("empty", "Die Tabelle enthält keine Datenzeilen.")]
    definition = CATALOG[entity_type]
    if not mapping.get(definition.key):
        label = definition.field(definition.key).label_de
        return [_issue("key_column_missing", f"Der Schlüsselspalte „{label}“ ist keine Spalte zugeordnet.")]
    if valid_count == 0:
        return [_issue("no_valid_rows", "Keine Zeile ist gültig. Bitte die Spaltenzuordnung prüfen.")]
    return []


def _issue(code: str, message: str) -> FileErrorDict:
    return {"code": code, "message_de": message}


def duplicate_entity_issues(entity_types: Sequence[EntityType | None]) -> list[FileErrorDict | None]:
    """One entry per table: an issue when another table has the same entity type."""
    counts = Counter(et for et in entity_types if et is not None)
    return [
        _issue("duplicate_entity", f"Mehrere Tabellen enthalten „{CATALOG[et].label_de_plural}“.")
        if et is not None and counts[et] > 1
        else None
        for et in entity_types
    ]


def is_blocking(issues: Iterable[Mapping[str, str]]) -> bool:
    return any(issue["code"] not in NON_BLOCKING_CODES for issue in issues)
