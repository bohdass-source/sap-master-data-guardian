"""Hostile uploads and spreadsheet injection."""

import io
import json
import re
import time
import zipfile
from collections.abc import Callable

import pytest
from app.core.config import Settings
from app.core.errors import AppError, PayloadTooLargeError, UnsupportedFileError
from app.services import file_parsing
from app.services.csv_safety import escape_cell
from app.services.file_parsing import CellBudget, parse_file
from openpyxl import Workbook

SETTINGS = Settings()
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def small_workbook(cell: object = "x") -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["premise_number", "floor"])
    sheet.append(["1", cell])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def rebuilt(
    data: bytes, change: Callable[[str, bytes], bytes], extra: dict[str, bytes] | None = None
) -> bytes:
    """Copy of a workbook with changed or additional archive members."""
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for name in source.namelist():
            target.writestr(name, change(name, source.read(name)))
        for name, content in (extra or {}).items():
            target.writestr(name, content)
    return buffer.getvalue()


def unchanged(_: str, content: bytes) -> bytes:
    return content


def error_codes(name: str, data: bytes) -> list[str]:
    return [e["code"] for table in parse_file(name, None, data, SETTINGS) for e in table.errors]


# --- type and content -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "content_type", "data"),
    [
        ("a.exe", None, b"MZ"),
        ("a", None, b"key;b"),
        ("a.xls", None, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
        ("a.xlsm", None, small_workbook()),
        ("a.csv.xlsb", None, small_workbook()),
        ("a.csv", "text/csv", small_workbook()),
        ("a.csv", "text/csv", b"%PDF-1.7"),
        ("a.csv", "text/csv", b"<!DOCTYPE html><table></table>"),
        ("a.csv", "text/csv", b"key;b\n1;\x00\n"),
        ("a.csv", "text/csv", "key;b\n1;2\n".encode("utf-16")),
        ("a.csv", "image/png", b"key;b"),
        ("a.json", "application/json", b"\x1f\x8b\x08"),
        ("a.json", "text/html", b"[]"),
        ("a.xlsx", XLSX, b"key;b\n1;2\n"),
        ("a.xlsx", XLSX, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 encrypted"),
    ],
)
def test_files_that_are_not_what_they_claim(name: str, content_type: str | None, data: bytes) -> None:
    with pytest.raises(UnsupportedFileError):
        parse_file(name, content_type, data, SETTINGS)


def test_file_size_limit() -> None:
    with pytest.raises(PayloadTooLargeError):
        parse_file("a.csv", None, b"x" * 101, Settings(max_upload_bytes=100))


# --- workbooks ------------------------------------------------------------------------------------


def test_macro_project_in_a_renamed_workbook() -> None:
    with pytest.raises(UnsupportedFileError, match="Makros"):
        parse_file(
            "a.xlsx", XLSX, rebuilt(small_workbook(), unchanged, {"xl/vbaProject.bin": b"x"}), SETTINGS
        )


def test_macro_content_type_without_macro_project() -> None:
    def macro_type(name: str, content: bytes) -> bytes:
        plain = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
        if name != "[Content_Types].xml":
            return content
        assert plain in content
        return content.replace(plain, b"application/vnd.ms-excel.sheet.macroEnabled.main+xml")

    with pytest.raises(UnsupportedFileError, match="Makros"):
        parse_file("a.xlsx", XLSX, rebuilt(small_workbook(), macro_type), SETTINGS)


def test_other_zip_archives_are_not_workbooks() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("a.txt", "x")
    with pytest.raises(UnsupportedFileError):
        parse_file("a.xlsx", XLSX, buffer.getvalue(), SETTINGS)


def test_zip_bomb_by_ratio_is_rejected_before_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(file_parsing, "load_workbook", lambda *a, **k: pytest.fail("must not be opened"))
    bomb = rebuilt(small_workbook(), unchanged, {"xl/worksheets/sheet2.xml": b" " * (30 * 1024 * 1024)})
    assert len(bomb) < 100_000
    with pytest.raises(PayloadTooLargeError, match="komprimiert"):
        parse_file("a.xlsx", XLSX, bomb, SETTINGS)


def test_zip_bomb_by_size_and_by_number_of_entries() -> None:
    with pytest.raises(PayloadTooLargeError):
        parse_file("a.xlsx", XLSX, small_workbook(), Settings(max_xlsx_uncompressed_bytes=1000))
    many = rebuilt(small_workbook(), unchanged, {f"xl/media/{i}": b"" for i in range(1001)})
    with pytest.raises(PayloadTooLargeError):
        parse_file("a.xlsx", XLSX, many, SETTINGS)


def test_huge_declared_dimension_costs_nothing() -> None:
    def lie(name: str, content: bytes) -> bytes:
        if not name.startswith("xl/worksheets/"):
            return content
        assert b'<dimension ref="A1:B2"' in content
        return content.replace(b'<dimension ref="A1:B2"', b'<dimension ref="A1:XFD1048576"')

    started = time.monotonic()
    [table] = parse_file("a.xlsx", XLSX, rebuilt(small_workbook(), lie), SETTINGS)
    assert len(table.rows) == 1
    assert time.monotonic() - started < 2


def test_xml_entity_expansion_is_not_processed() -> None:
    entities = b"".join(
        b'<!ENTITY e%d "%s">' % (i, b"&e%d;" % (i - 1) * 10 if i else b"boom") for i in range(8)
    )

    def attack(name: str, content: bytes) -> bytes:
        if name != "xl/worksheets/sheet1.xml":
            return content
        body = content[content.index(b"<worksheet") :].replace(
            b"</sheetData>", b'<row r="9"><c r="A9" t="inlineStr"><is><t>&e7;</t></is></c></row></sheetData>'
        )
        return b'<?xml version="1.0"?><!DOCTYPE x [' + entities + b"]>" + body

    assert error_codes("a.xlsx", rebuilt(small_workbook(), attack)) == ["unreadable"]


def test_damaged_workbook_is_reported_not_raised() -> None:
    data = small_workbook()
    assert error_codes("a.xlsx", data[: len(data) // 2]) == ["unreadable"]


def test_formulas_are_neither_evaluated_nor_imported_as_text() -> None:
    [table] = parse_file("a.xlsx", XLSX, small_workbook('=HYPERLINK("http://x.invalid","y")'), SETTINGS)
    assert table.rows[0].values["floor"] is None
    assert [e["code"] for e in table.errors] == ["formula_without_value"]
    assert "B2" in table.errors[0]["message_de"]


def test_cached_formula_results_are_used() -> None:
    def with_result(name: str, content: bytes) -> bytes:
        if name != "xl/worksheets/sheet1.xml":
            return content
        assert (
            b"<f>1+1</f><v></v>" in content or b"<f>1+1</f><v />" in content or b"<f>1+1</f><v/>" in content
        )
        for empty in (b"<v></v>", b"<v />", b"<v/>"):
            content = content.replace(b"<f>1+1</f>" + empty, b"<f>1+1</f><v>2</v>")
        return content

    [table] = parse_file("a.xlsx", XLSX, rebuilt(small_workbook("=1+1"), with_result), SETTINGS)
    assert table.errors == []
    assert table.rows[0].values["floor"] == "2"


def test_error_messages_do_not_contain_file_content() -> None:
    for name, data in (("a.csv", b'key;b\n1;"Geheim\n'), ("a.json", b'[{"a": "Geheim"')):
        [table] = parse_file(name, None, data, SETTINGS)
        assert "Geheim" not in str(table.errors)
    with pytest.raises(AppError) as caught:
        parse_file("a.csv", "text/csv", b"%PDF Geheim", SETTINGS)
    assert "Geheim" not in caught.value.message_de


# --- CSV injection --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    ["=1+1", "+49 000 1", "-1", "@SUM(A1)", "\t=1", "\rx", "\nx", "  =1", "\u00a0=1", "=cmd|' /C calc'!A0"],
)
def test_escape_cell_prefixes_possible_formulas(value: str) -> None:
    assert escape_cell(value) == "'" + value


@pytest.mark.parametrize("value", ["", "Müller", "0010", "a=b", "12-3", None, 5, -5, 1.5])
def test_escape_cell_leaves_other_values_alone(value: object) -> None:
    assert escape_cell(value) == value


def test_small_json_that_expands_to_many_cells_is_rejected() -> None:
    wide = {f"c{i}": "" for i in range(200)}
    group = [wide, *({} for _ in range(5_000))]
    data = json.dumps({"a": group, "b": group, "c": group}).encode()
    limited = Settings(max_cells_per_import=2_000_000)
    with pytest.raises(PayloadTooLargeError):
        parse_file("a.json", None, data, limited)


def test_all_files_of_a_request_share_the_cell_limit() -> None:
    data = b"a;b\n1;2\n3;4\n"
    budget = CellBudget(6)
    parse_file("a.csv", None, data, SETTINGS, budget)
    with pytest.raises(PayloadTooLargeError):
        parse_file("b.csv", None, data, SETTINGS, budget)


def test_blank_cells_at_the_right_edge_cannot_block_the_server() -> None:
    row = '<row r="{0}"><c r="XFD{0}"/></row>'
    rows = "".join(row.format(n) for n in range(1, 20_001))

    def blank_rows(name: str, content: bytes) -> bytes:
        if name != "xl/worksheets/sheet1.xml":
            return content
        return re.sub(rb"<sheetData>.*</sheetData>", f"<sheetData>{rows}</sheetData>".encode(), content)

    started = time.perf_counter()
    with pytest.raises(PayloadTooLargeError):
        parse_file("a.xlsx", XLSX, rebuilt(small_workbook(), blank_rows), SETTINGS)
    assert time.perf_counter() - started < 5
