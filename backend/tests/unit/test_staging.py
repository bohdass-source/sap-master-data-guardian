from datetime import date
from typing import Any

import pytest
from app.domain.catalog import CATALOG, FieldType
from app.domain.enums import EntityType, RowStatus
from app.services import staging

E = EntityType


def validate(entity_type: EntityType, rows: list[dict[str, Any]]) -> list[staging.RowResult]:
    columns = list(rows[0])
    mapping = staging.suggest_mapping(entity_type, columns)
    return list(staging.validate_rows(entity_type, mapping, columns, enumerate(rows, start=2)))


# --- detection and mapping ------------------------------------------------------------------------


@pytest.mark.parametrize("entity_type", list(EntityType))
def test_entity_type_is_recognised_by_every_label(entity_type: EntityType) -> None:
    definition = CATALOG[entity_type]
    technical = list(definition.field_names)
    german = [f.label_de for f in definition.fields]
    for name in (entity_type.value, definition.label_de, definition.label_de_plural):
        assert staging.detect_entity_type(name, technical) is entity_type
        assert staging.detect_entity_type(f"Export_{name.upper()}_2025", german) is entity_type
    assert staging.detect_entity_type("Tabelle1", technical) is entity_type
    assert staging.detect_entity_type("Tabelle1", german) is entity_type


@pytest.mark.parametrize("entity_type", list(EntityType))
def test_mapping_by_name_label_and_alias(entity_type: EntityType) -> None:
    fields = CATALOG[entity_type].fields
    for columns in (
        [f.name.upper() for f in fields],
        [f.label_de.replace("ß", "ss").replace("ä", "ae").replace("ü", "ue") for f in fields],
        [(f.aliases[0] if f.aliases else f.name).replace("_", "-") for f in fields],
    ):
        mapping = staging.suggest_mapping(entity_type, columns)
        assert mapping == {f.name: c for f, c in zip(fields, columns, strict=True)}


def test_columns_decide_when_the_file_name_is_misleading() -> None:
    columns = list(CATALOG[E.DEVICE].field_names)
    assert staging.detect_entity_type("vertrag", columns) is E.DEVICE


def test_unknown_tables_are_not_guessed() -> None:
    assert staging.detect_entity_type("Hinweise", ["Autor", "Datum"]) is None
    assert staging.detect_entity_type("Hinweise", []) is None


def test_a_column_is_used_only_once() -> None:
    mapping = staging.suggest_mapping(E.BUSINESS_PARTNER, ["partner_number", "GP-Nummer", "Ort"])
    assert mapping["partner_number"] == "partner_number"
    assert [v for v in mapping.values() if v] == ["partner_number", "Ort"]


# --- values ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("31.12.2024", date(2024, 12, 31)),
        ("1.2.2024", date(2024, 2, 1)),
        ("2024-02-29", date(2024, 2, 29)),
        ("2024-02-29T00:00:00", date(2024, 2, 29)),
        (" 2024-02-29 ", date(2024, 2, 29)),
        ("00.00.0000", None),
        ("", None),
        ("   ", None),
    ],
)
def test_dates(text: str, expected: date | None) -> None:
    assert staging.convert(CATALOG[E.CONTRACT].field("valid_from"), text) == expected


@pytest.mark.parametrize(
    "text", ["2023-02-29", "31.02.2024", "12/31/2024", "20240101", "45292", "2024-01-01 12:30:00", "١.١.٢٠٢٤"]
)
def test_invalid_dates_are_rejected(text: str) -> None:
    [result] = validate(E.CONTRACT, [{"contract_number": "1", "valid_from": text}])
    assert result.status is RowStatus.REJECTED
    assert result.errors[0]["code"] == "invalid_date"


def test_open_end_of_sap_exports_becomes_blank_for_valid_to_only() -> None:
    contract = CATALOG[E.CONTRACT]
    assert staging.convert(contract.field("valid_to"), "31.12.9999") is None
    assert staging.convert(contract.field("valid_from"), "31.12.9999") == date(9999, 12, 31)


def test_enums_ignore_case_and_know_the_german_spelling() -> None:
    assert staging.convert(CATALOG[E.DEVICE].field("division"), "Strom") == "STROM"
    assert (
        staging.convert(CATALOG[E.BUSINESS_PARTNER].field("partner_type"), "Organisation") == "ORGANIZATION"
    )


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("division", "WASSER", "invalid_value"),
        ("division", "Organisation", "invalid_value"),
        ("register_count", "zwei", "invalid_integer"),
        ("register_count", "-1", "invalid_integer"),
        ("register_count", "2,0", "invalid_integer"),
        ("register_count", "9999999999", "invalid_integer"),
        ("serial_number", "x" * 41, "too_long"),
        ("serial_number", "a\x07b", "control_characters"),
        ("serial_number", "#REF!", "spreadsheet_error"),
    ],
)
def test_values_that_cannot_be_stored(field: str, value: str, code: str) -> None:
    [result] = validate(E.DEVICE, [{"device_number": "1", field: value}])
    assert result.values is None
    assert [(e["field"], e["code"]) for e in result.errors] == [(field, code)]


def test_text_is_trimmed_and_composed_but_not_changed_otherwise() -> None:
    field = CATALOG[E.DEVICE].field("serial_number")
    assert staging.convert(field, "  0012 ") == "0012"
    assert staging.convert(field, "Mu\u0308ller\nNord") == "Müller Nord"


# --- rows -----------------------------------------------------------------------------------------


def test_blank_and_broken_values_are_accepted_because_the_rules_report_them() -> None:
    [result] = validate(
        E.CONTRACT, [{"contract_number": "0001", "account_number": "", "installation_number": "UNKNOWN"}]
    )
    assert result.values is not None
    assert result.values["contract_number"] == "0001"
    assert result.values["account_number"] is None
    assert result.values["valid_to"] is None


def test_missing_and_repeated_keys() -> None:
    rows = [
        {"premise_number": "1", "floor": "x" * 21},  # rejected, so the key is still free
        {"premise_number": "1", "floor": "EG"},
        {"premise_number": "1", "floor": "DG"},
        {"premise_number": " ", "floor": "DG"},
    ]
    results = validate(E.PREMISE, rows)
    assert [[e["code"] for e in r.errors] for r in results] == [
        ["too_long"],
        [],
        ["duplicate_key"],
        ["key_missing"],
    ]
    assert "Zeile 3" in str(results[2].errors[0]["message_de"])


def test_shifted_rows_are_rejected() -> None:
    results = staging.validate_rows(
        E.PREMISE, {"premise_number": "a"}, ["a", "b"], [(2, {"a": "1"}), (3, {"a": "1", "b": "2", "c": "3"})]
    )
    assert [r.errors[0]["code"] for r in results] == ["column_count", "column_count"]


def test_all_errors_of_a_row_are_reported_without_repeating_values() -> None:
    secret = "Geheimname"
    row = {
        "partner_number": "",
        "partner_type": secret,
        "last_name": secret * 20,
        "changed_on": secret,
        "country": secret,
    }
    [result] = validate(E.BUSINESS_PARTNER, [row])
    assert len(result.errors) == 5
    assert secret not in str(result.errors)
    assert "Nachname" in str(result.errors)


def test_every_field_type_is_converted() -> None:
    samples = {FieldType.DATE: "01.01.2020", FieldType.INTEGER: "3", FieldType.STRING: "x"}
    for definition in CATALOG.values():
        row = {f.name: samples.get(f.type) or f.enum_values[0] for f in definition.fields}
        [result] = validate(definition.type, [row])
        assert result.values is not None, definition.type


# --- file-level checks ----------------------------------------------------------------------------


def test_file_issues() -> None:
    def codes(entity_type: EntityType | None, mapping: dict[str, str | None], **kwargs: Any) -> list[str]:
        numbers = {"row_count": 1, "valid_count": 1} | kwargs
        return [i["code"] for i in staging.file_issues(entity_type, mapping, **numbers)]

    mapped: dict[str, str | None] = {"premise_number": "a"}
    assert codes(None, {}) == ["entity_unknown"]
    assert codes(None, {}, optional=True) == ["sheet_ignored"]
    assert codes(E.PREMISE, {"floor": "a"}) == ["key_column_missing"]
    assert codes(E.PREMISE, mapped, row_count=0, valid_count=0) == ["empty"]
    assert codes(E.PREMISE, mapped, valid_count=0) == ["no_valid_rows"]
    assert codes(E.PREMISE, mapped) == []


def test_two_tables_for_the_same_entity_block_each_other() -> None:
    issues = staging.duplicate_entity_issues([E.PREMISE, None, E.PREMISE, E.DEVICE, None])
    assert [i["code"] if i else None for i in issues] == [
        "duplicate_entity",
        None,
        "duplicate_entity",
        None,
        None,
    ]
