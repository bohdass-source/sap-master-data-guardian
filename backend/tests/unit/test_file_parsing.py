import io
import json
from datetime import date, datetime
from typing import Any

import pytest
from app.core.config import Settings
from app.core.errors import PayloadTooLargeError
from app.services.file_parsing import ParsedTable, parse_file, safe_filename
from openpyxl import Workbook

SETTINGS = Settings(max_rows_per_file=20)


def parse(name: str, data: bytes | str, content_type: str | None = None) -> list[ParsedTable]:
    raw = data.encode() if isinstance(data, str) else data
    return parse_file(name, content_type, raw, SETTINGS)


def workbook(sheets: dict[str, list[list[Any]]]) -> bytes:
    book = Workbook()
    book.remove(book.active)  # type: ignore[arg-type]
    for title, rows in sheets.items():
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def values(table: ParsedTable) -> list[list[str | None]]:
    return [list(r.values.values()) for r in table.rows]


def codes(table: ParsedTable) -> list[str]:
    return [e["code"] for e in table.errors]


# --- CSV ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("delimiter", [";", ",", "\t"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_csv_delimiters_and_encodings(delimiter: str, encoding: str) -> None:
    text = (
        delimiter.join(["GP-Nummer", "Straße"]) + "\r\n" + delimiter.join(["0010", "Mühlenstraße"]) + "\r\n"
    )
    [table] = parse("partner.csv", text.encode(encoding), "text/csv")
    assert table.columns == ["GP-Nummer", "Straße"]
    assert table.rows[0].values == {"GP-Nummer": "0010", "Straße": "Mühlenstraße"}
    assert table.rows[0].number == 2
    assert table.errors == []


def test_csv_quotes_newlines_and_other_delimiters_inside_values() -> None:
    [table] = parse("a.csv", 'key;"note, long, with, commas"\n1;"a;b\nc ""d"""\n')
    assert table.columns == ["key", "note, long, with, commas"]
    assert values(table) == [["1", 'a;b\nc "d"']]


def test_csv_keeps_text_that_pandas_would_convert() -> None:
    [table] = parse("a.csv", "key;b;c;d\n007;NA;1e5;true\n")
    assert values(table) == [["007", "NA", "1e5", "true"]]


def test_csv_blank_lines_are_skipped_but_counted() -> None:
    [table] = parse("a.csv", "key;b\n\n1;x\n;\n2;y\n")
    assert [r.number for r in table.rows] == [3, 5]


def test_csv_rows_with_a_wrong_number_of_cells_stay_recognisable() -> None:
    [table] = parse("a.csv", "key;b\n1\n2;x;y\n3;x;\n")
    short, long, trailing = (set(r.values) for r in table.rows)
    assert short == {"key"}
    assert len(long) == 3
    assert trailing == {"key", "b"}


def test_csv_header_problems() -> None:
    [table] = parse("a.csv", "key;b;b;;\n1;2;3;4;\n")
    assert table.columns == ["key", "b", "b (3)", "Spalte 4 (ohne Überschrift)"]
    assert codes(table) == ["duplicate_header"]


@pytest.mark.parametrize("content", ["", "  \n \n", "\ufeff"])
def test_empty_files(content: str) -> None:
    [table] = parse("a.csv", content)
    assert codes(table) == ["empty"]


def test_csv_with_broken_quotes_is_unreadable() -> None:
    [table] = parse("a.csv", 'key;b\n1;"open\n2;x\n')
    assert codes(table) == ["unreadable"]


def test_csv_with_unreadable_encoding() -> None:
    [table] = parse("a.csv", b"key;b\n1;\x81\x01\n")
    assert codes(table) == ["unreadable"]


def test_row_limit() -> None:
    with pytest.raises(PayloadTooLargeError):
        parse("a.csv", "key\n" + "1\n" * 21)
    with pytest.raises(PayloadTooLargeError):
        parse("a.json", json.dumps([{"key": "1"}] * 21))
    with pytest.raises(PayloadTooLargeError):
        parse("a.xlsx", workbook({"A": [["key"], *[[i] for i in range(1, 22)]]}))


# --- JSON -----------------------------------------------------------------------------------------


def test_json_list_of_objects() -> None:
    [table] = parse("anlagen.json", '[{"a": "01", "b": 2.50}, {"a": "02", "c": true, "b": null}]')
    assert table.columns == ["a", "b", "c"]
    assert values(table) == [["01", "2.50", None], ["02", None, "true"]]
    assert [r.number for r in table.rows] == [1, 2]


def test_json_object_keyed_by_entity_type() -> None:
    tables = parse("export.json", '{"contracts": [{"contract_number": "1"}], "premises": []}')
    assert [t.hint for t in tables] == ["contracts", "premises"]
    assert [codes(t) for t in tables] == [[], ["empty"]]
    assert tables[0].filename == "export.json - contracts"


@pytest.mark.parametrize(
    "content",
    [
        "[1, 2]",
        '{"a": 1}',
        "{}",
        '"text"',
        "[{]",
        '[{"a": NaN}]',
        '[{"a": {"nested": 1}}]',
        '[{"a": "\\u0000"}]',
        '[{"a": "\\ud800"}]',
        '[{"\\u0000": "a"}]',
        "[" * 100_000,
    ],
)
def test_json_that_cannot_be_used(content: str) -> None:
    [table] = parse("a.json", content)
    assert codes(table) == ["unreadable"]


# --- XLSX -----------------------------------------------------------------------------------------


def test_xlsx_cell_types_become_text() -> None:
    data = workbook(
        {
            "Geräte": [
                ["a", "b", "c", "d", "e"],
                ["007", 7, 7.0, date(2024, 2, 29), True],
                [None, 1.5, None, datetime.fromisoformat("2024-01-01 12:30")],
            ]
        }
    )
    [table] = parse("x.xlsx", data)
    assert values(table) == [
        ["007", "7", "7", "2024-02-29", "true"],
        [None, "1.5", None, "2024-01-01 12:30:00", None],
    ]


def test_xlsx_number_format_restores_leading_zeros() -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["key"])
    sheet.append([10000001])
    sheet["A2"].number_format = "0000000000"
    buffer = io.BytesIO()
    book.save(buffer)
    [table] = parse("x.xlsx", buffer.getvalue())
    assert values(table) == [["0010000001"]]


def test_xlsx_one_table_per_sheet_and_empty_sheets_are_skipped() -> None:
    tables = parse(
        "x.xlsx",
        workbook(
            {"Verträge": [["a"], [1]], "Leer": [], "Anlagen": [[], [None, None], ["a", "b"], [None, 2]]}
        ),
    )
    assert [t.hint for t in tables] == ["Verträge", "Anlagen"]
    assert tables[1].rows[0].number == 4
    assert tables[1].rows[0].values == {"a": None, "b": "2"}


def test_xlsx_values_without_header_are_kept() -> None:
    [table] = parse("x.xlsx", workbook({"A": [["a"], [1, "x"]]}))
    assert table.rows[0].values == {"a": "1", "Spalte 2 (ohne Überschrift)": "x"}


def test_workbook_without_data() -> None:
    [table] = parse("x.xlsx", workbook({"A": []}))
    assert codes(table) == ["empty"]


# --- file names -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("../../etc/passwd.csv", "passwd.csv"),
        ("C:\\Temp\\Verträge 2025.csv", "Verträge 2025.csv"),
        ("a\x00b\n.csv", "ab.csv"),
        ("\u202evsc.exe.csv", "vsc.exe.csv"),
        ('<img src="x">.csv', "img src=x.csv"),
        ("...", "datei"),
        ("", "datei"),
    ],
)
def test_safe_filename(given: str, expected: str) -> None:
    assert safe_filename(given) == expected


def test_long_file_names_keep_their_extension() -> None:
    name = safe_filename("x" * 500 + ".csv")
    assert len(name) == 200
    assert name.endswith(".csv")
