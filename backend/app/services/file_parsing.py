"""Turns uploaded CSV, XLSX and JSON files into plain text tables.

Uploads are untrusted. They are parsed in memory and never written to disk; type, size and
structure are checked before a parser sees them. Two kinds of problems are kept apart:

* The file is not what it claims to be, or it is dangerous or too large -> AppError (413/415),
  nothing is stored.
* The file is acceptable but its content cannot be used -> `ParsedTable.errors`, shown to the
  user in the import job.

The csv module is used instead of pandas on purpose: pandas pads or drops cells of rows with a
wrong number of columns, and such rows must be reported.
"""

import csv
import hashlib
import io
import json
import logging
import re
import unicodedata
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any

from defusedxml.ElementTree import fromstring as parse_xml
from openpyxl import load_workbook

from app.core.config import Settings
from app.core.errors import AppError, PayloadTooLargeError, UnsupportedFileError

log = logging.getLogger("app.imports")

type FileError = dict[str, str]  # shape: app.schemas.datasets.FileIssue
type RawRow = dict[str, str | None]

MAX_COLUMNS = 200
MAX_SHEETS = 40
MAX_ZIP_ENTRIES = 1_000
MAX_ZIP_RATIO = 200  # spreadsheet XML usually shrinks to between 1/5 and 1/50
RATIO_CHECK_FROM_BYTES = 5 * 1024 * 1024  # tiny files may legitimately compress very well
EXCEL_MAX_ROW = 1_048_576

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_UNSPECIFIC_MIME = frozenset({"", "application/octet-stream"})
_MIME_TYPES: dict[str, frozenset[str]] = {
    # Windows browsers send the Excel type for .csv files.
    "csv": frozenset({"text/csv", "text/plain", "application/csv", "application/vnd.ms-excel"}),
    "xlsx": frozenset({_XLSX_MIME, "application/zip", "application/x-zip-compressed"}),
    "json": frozenset({"application/json", "text/json", "text/plain"}),
}
_ZIP_SIGNATURE = b"PK\x03\x04"
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # old .xls and encrypted Office files
_FOREIGN_SIGNATURES = (b"PK", _OLE_SIGNATURE, b"%PDF", b"\x1f\x8b", b"MZ", b"\x7fELF", b"\x89PNG", b"{\\rtf")
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_NOT_STORABLE = re.compile("[\x00\ud800-\udfff]")
_MARKUP_START = (b"<!doctype", b"<html", b"<?xml", b"<table")


@dataclass(frozen=True, slots=True)
class ParsedRow:
    number: int  # as the user sees it: row of the sheet or file, header = 1
    values: RawRow


@dataclass(slots=True)
class ParsedTable:
    filename: str  # safe display name, never used as a path
    file_format: str
    hint: str  # sheet name, JSON key or file name; used to recognise the entity type
    size_bytes: int
    sha256: str
    columns: list[str] = field(default_factory=list)
    rows: list[ParsedRow] = field(default_factory=list)
    errors: list[FileError] = field(default_factory=list)


class _Unreadable(Exception):
    """The content cannot be used; the German message is stored as a file error."""

    def __init__(self, message_de: str, code: str = "unreadable") -> None:
        super().__init__(message_de)
        self.error: FileError = {"code": code, "message_de": message_de}


class CellBudget:
    """Upper limit for the cells of one import, counted before memory or time is spent on them."""

    def __init__(self, limit: int) -> None:
        self._left = limit

    def spend(self, cells: int) -> None:
        self._left -= cells
        if self._left < 0:
            raise PayloadTooLargeError(
                "Der Import enthält zu viele Zellen. Bitte leere Spalten entfernen oder die Daten aufteilen."
            )


@dataclass(slots=True)
class _Table:
    hint: str
    columns: list[str]
    rows: list[ParsedRow]
    errors: list[FileError] = field(default_factory=list)


# --- entry point --------------------------------------------------------------------------


def parse_file(
    filename: str,
    content_type: str | None,
    data: bytes,
    settings: Settings,
    budget: CellBudget | None = None,
) -> list[ParsedTable]:
    """One table per CSV file, per sheet of a workbook or per entity group of a JSON file.

    Files of the same import share one `budget`.
    """
    budget = budget or CellBudget(settings.max_cells_per_import)
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLargeError(
            f"Eine Datei darf höchstens {settings.max_upload_bytes // (1024 * 1024)} MB groß sein."
        )
    name = safe_filename(filename)
    file_format = _checked_format(name, content_type, data)
    stem = name.rsplit(".", 1)[0]
    digest = hashlib.sha256(data).hexdigest()

    def result(table: _Table, display: str) -> ParsedTable:
        return ParsedTable(
            filename=display,
            file_format=file_format,
            hint=table.hint,
            size_bytes=len(data),
            sha256=digest,
            columns=table.columns,
            rows=table.rows,
            errors=table.errors,
        )

    try:
        if not data.strip():
            raise _Unreadable("Die Datei ist leer.", "empty")
        if file_format == "csv":
            tables = [_parse_csv(data, stem, settings.max_rows_per_file, budget)]
        elif file_format == "json":
            tables = _parse_json(data, stem, settings.max_rows_per_file, budget)
        else:
            tables = _parse_xlsx(data, stem, settings, budget)
    except _Unreadable as exc:
        return [result(_Table(stem, [], [], [exc.error]), name)]
    if len(tables) == 1:
        return [result(tables[0], name)]
    return [result(table, safe_filename(f"{name} - {table.hint}")) for table in tables]


def safe_filename(filename: str) -> str:
    """Display name without path parts, control characters or invisible direction marks."""
    name = unicodedata.normalize("NFC", filename.replace("\\", "/").rsplit("/", 1)[-1])
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C" and c not in '<>:"|?*')
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > 200:
        stem, dot, extension = name.rpartition(".")
        name = (
            f"{stem[: 200 - len(extension) - 1]}{dot}{extension}"
            if dot and len(extension) < 10
            else name[:200]
        )
    return name or "datei"


def _checked_format(name: str, content_type: str | None, data: bytes) -> str:
    """Extension, declared type and real content must agree."""
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension in ("xlsm", "xltm", "xlsb"):
        raise UnsupportedFileError(
            "Arbeitsmappen mit Makros werden nicht angenommen. Bitte als .xlsx speichern."
        )
    if extension not in _MIME_TYPES:
        raise UnsupportedFileError("Dateityp nicht unterstützt. Erlaubt sind CSV, XLSX und JSON.")
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared not in _MIME_TYPES[extension] | _UNSPECIFIC_MIME:
        raise UnsupportedFileError(f"Der angegebene Dateityp passt nicht zur Endung .{extension}.")

    mismatch = UnsupportedFileError(f"Der Inhalt der Datei passt nicht zur Endung .{extension}.")
    if extension == "xlsx":
        if data.startswith(_OLE_SIGNATURE):
            raise UnsupportedFileError(
                "Die Arbeitsmappe ist verschlüsselt oder hat das alte Format .xls. "
                "Bitte ohne Kennwort als .xlsx speichern."
            )
        if data and not data.startswith(_ZIP_SIGNATURE):
            raise mismatch
    elif data.startswith(_FOREIGN_SIGNATURES) or data[:200].lstrip().lower().startswith(_MARKUP_START):
        raise mismatch
    elif b"\x00" in data:
        raise UnsupportedFileError(
            "Die Datei enthält Nullbytes (Binärdatei oder UTF-16). Bitte als UTF-8 speichern."
        )
    return extension


def _too_many_rows(limit: int) -> PayloadTooLargeError:
    return PayloadTooLargeError(f"Eine Tabelle darf höchstens {limit} Zeilen enthalten.")


# --- shared table building ----------------------------------------------------------------


def _unnamed(position: int) -> str:
    return f"Spalte {position} (ohne Überschrift)"


def _header(cells: Sequence[str]) -> tuple[list[str], list[FileError]]:
    """Unique column names. Cells without a name get their position."""
    if len(cells) > MAX_COLUMNS:
        raise _Unreadable(f"Die Tabelle hat mehr als {MAX_COLUMNS} Spalten.", "too_many_columns")
    names: list[str] = []
    repeated: list[int] = []
    for position, cell in enumerate(cells, start=1):
        name = " ".join(cell.split())[:120] or _unnamed(position)
        if name in names:
            repeated.append(position)
            name = f"{name} ({position})"
        names.append(name)
    if not repeated:
        return names, []
    positions = ", ".join(map(str, repeated))
    message = f"Spaltenüberschriften kommen mehrfach vor (Spalte {positions})."
    return names, [{"code": "duplicate_header", "message_de": message}]


def _without_empty_unnamed_columns(table: _Table, header: Sequence[str]) -> _Table:
    """Spreadsheets often export empty columns at the end; they carry no information."""
    empty = {
        column
        for column, cell in zip(table.columns, header, strict=True)
        if not cell.strip() and not any(row.values.get(column) for row in table.rows)
    }
    if empty:
        table.columns = [c for c in table.columns if c not in empty]
        for row in table.rows:
            for column in empty:
                row.values.pop(column, None)
    return table


def _storable(text: str) -> bool:
    """PostgreSQL cannot store NUL or lone surrogates."""
    return _NOT_STORABLE.search(text) is None


# --- CSV ----------------------------------------------------------------------------------


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        # cp1252 accepts almost every byte; control characters show that it is not text.
        if not _CONTROL_CHARACTERS.search(text):
            return text
    raise _Unreadable("Die Zeichenkodierung ist nicht lesbar. Bitte als UTF-8 speichern.")


def _detect_delimiter(text: str) -> str:
    """The candidate that occurs most often in the header line, outside of quotes."""
    counts = dict.fromkeys(";,\t", 0)
    quoted = False
    for char in text.lstrip("\r\n")[:65_536]:
        if char == '"':
            quoted = not quoted
        elif not quoted and char in "\r\n":
            break
        elif not quoted and char in counts:
            counts[char] += 1
    return max(counts, key=lambda c: counts[c])


def _parse_csv(data: bytes, hint: str, max_rows: int, budget: CellBudget) -> _Table:
    text = _decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_detect_delimiter(text), strict=True)
    header: list[str] | None = None
    columns: list[str] = []
    errors: list[FileError] = []
    rows: list[ParsedRow] = []
    try:
        for number, cells in enumerate(reader, start=1):
            if not any(c.strip() for c in cells):
                continue
            if header is None:
                header = cells
                columns, errors = _header(cells)
                continue
            if len(rows) >= max_rows:
                raise _too_many_rows(max_rows)
            budget.spend(max(len(columns), len(cells)))
            rows.append(ParsedRow(number, _csv_values(columns, cells)))
    except csv.Error as exc:
        raise _Unreadable(
            f"Die CSV-Struktur ist fehlerhaft (nahe Zeile {reader.line_num}). Bitte Anführungszeichen prüfen."
        ) from exc
    if header is None:
        raise _Unreadable("Die Datei ist leer.", "empty")
    return _without_empty_unnamed_columns(_Table(hint, columns, rows, errors), header)


def _csv_values(columns: Sequence[str], cells: Sequence[str]) -> RawRow:
    """A row with a wrong number of cells keeps a wrong set of keys, so that staging rejects it."""
    values: RawRow = dict(zip(columns, cells, strict=False))
    for position, cell in enumerate(cells[len(columns) :], start=len(columns) + 1):
        if cell.strip():
            values[f"Wert {position} (ohne Spalte)"] = cell
    return values


# --- JSON ---------------------------------------------------------------------------------


def _reject_constant(_: str) -> Any:
    raise ValueError("NaN and Infinity are not valid JSON")


def _parse_json(data: bytes, hint: str, max_rows: int, budget: CellBudget) -> list[_Table]:
    try:
        # Numbers stay text, so that no digit is changed.
        content = json.loads(
            data.decode("utf-8-sig"), parse_int=str, parse_float=str, parse_constant=_reject_constant
        )
    except (ValueError, RecursionError) as exc:
        raise _Unreadable("Die Datei enthält kein gültiges JSON in UTF-8.") from exc
    if isinstance(content, list):
        return [_json_table(hint, content, max_rows, budget)]
    if isinstance(content, dict) and content and all(isinstance(v, list) for v in content.values()):
        if len(content) > MAX_SHEETS:
            raise _Unreadable(f"Die Datei enthält mehr als {MAX_SHEETS} Gruppen.")
        return [_json_table(str(name)[:120], group, max_rows, budget) for name, group in content.items()]
    raise _Unreadable(
        "Erwartet wird eine Liste von Objekten oder ein Objekt mit einer Liste je Stammdatenart."
    )


def _json_table(hint: str, items: list[Any], max_rows: int, budget: CellBudget) -> _Table:
    if len(items) > max_rows:
        raise _too_many_rows(max_rows)
    if not _storable(hint):
        raise _Unreadable("Die Datei enthält nicht erlaubte Steuerzeichen.")
    if not items:
        return _Table(
            hint, [], [], [{"code": "empty", "message_de": "Die Tabelle enthält keine Datensätze."}]
        )
    names: dict[str, None] = {}
    for number, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise _Unreadable(f"Eintrag {number} ist kein JSON-Objekt.")
        names.update(dict.fromkeys(item))
        if len(names) > MAX_COLUMNS:
            raise _Unreadable(f"Die Tabelle hat mehr als {MAX_COLUMNS} Spalten.", "too_many_columns")
    if any(not _storable(n) for n in names):
        raise _Unreadable("Die Datei enthält nicht erlaubte Steuerzeichen.")
    budget.spend(len(names) * len(items))
    rows = [
        ParsedRow(number, {name: _json_value(item.get(name), number) for name in names})
        for number, item in enumerate(items, start=1)
    ]
    return _Table(hint, list(names), rows)


def _json_value(value: Any, number: int) -> str | None:
    if value is None or isinstance(value, str):
        if value and not _storable(value):
            raise _Unreadable(f"Eintrag {number} enthält nicht erlaubte Steuerzeichen.")
        return value
    if isinstance(value, bool):
        return str(value).lower()
    raise _Unreadable(f"Eintrag {number} enthält verschachtelte Werte. Erwartet werden einfache Felder.")


# --- XLSX ---------------------------------------------------------------------------------


def _parse_xlsx(data: bytes, hint: str, settings: Settings, budget: CellBudget) -> list[_Table]:
    try:
        has_formulas = _inspect_archive(data, settings.max_xlsx_uncompressed_bytes)
        tables = list(_sheets(data, has_formulas, settings, budget))
    except (AppError, _Unreadable):
        raise
    except Exception as exc:
        # openpyxl raises many different error types for damaged or hostile files.
        log.warning("workbook could not be read: %s", type(exc).__name__)
        raise _Unreadable("Die Arbeitsmappe ist beschädigt oder kein gültiges XLSX.") from exc
    if not tables:
        raise _Unreadable("Die Arbeitsmappe enthält keine Daten.", "empty")
    if len(tables) == 1:
        # The sheet of a single-table workbook is often called "Tabelle1"; the file name says more.
        tables[0].hint = f"{tables[0].hint} {hint}"
    return tables


def _inspect_archive(data: bytes, max_uncompressed: int) -> bool:
    """Check the ZIP container before openpyxl reads it. Returns whether formulas occur.

    zipfile never yields more bytes than an entry declares, so the declared sizes are a safe limit.
    """
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        total = sum(e.file_size for e in entries)
        packed = sum(e.compress_size for e in entries)
        if len(entries) > MAX_ZIP_ENTRIES or total > max_uncompressed:
            raise PayloadTooLargeError("Die Arbeitsmappe ist entpackt zu groß.")
        if total > RATIO_CHECK_FROM_BYTES and total > MAX_ZIP_RATIO * max(packed, 1):
            raise PayloadTooLargeError(
                "Die Arbeitsmappe ist ungewöhnlich stark komprimiert und wird abgelehnt."
            )
        if any(e.flag_bits & 0x1 for e in entries):
            raise UnsupportedFileError("Verschlüsselte Arbeitsmappen werden nicht angenommen.")

        names = [e.filename.lower() for e in entries]
        if "[content_types].xml" not in names or not any(n.startswith("xl/") for n in names):
            raise UnsupportedFileError("Der Inhalt der Datei passt nicht zur Endung .xlsx.")
        types_entry = entries[names.index("[content_types].xml")]
        content_types = {
            str(node.get("ContentType", "")).lower() for node in parse_xml(archive.read(types_entry)).iter()
        }
        macros = any("vbaproject" in n for n in names) or any(
            "macroenabled" in t or "vbaproject" in t for t in content_types
        )
        if macros:
            raise UnsupportedFileError("Arbeitsmappen mit Makros werden nicht angenommen.")
        return any(
            _contains_formula(archive, e)
            for e, name in zip(entries, names, strict=True)
            if name.startswith("xl/worksheets/") and name.endswith(".xml")
        )


def _contains_formula(archive: zipfile.ZipFile, entry: zipfile.ZipInfo) -> bool:
    pattern = re.compile(rb"<(?:\w+:)?f[\s/>]")
    tail = b""
    with archive.open(entry) as stream:
        while chunk := stream.read(1024 * 1024):
            if pattern.search(tail + chunk):
                return True
            tail = chunk[-64:]
    return False


def _sheets(data: bytes, has_formulas: bool, settings: Settings, budget: CellBudget) -> Iterator[_Table]:
    """Cached results only (data_only): formulas are never evaluated or imported as text."""
    # Blank cells are not stored, but reading them takes time.
    scan = CellBudget(settings.max_cells_per_import)
    formula_scan = CellBudget(settings.max_cells_per_import)
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    formulas = load_workbook(io.BytesIO(data), read_only=True, keep_links=False) if has_formulas else None
    try:
        if len(workbook.worksheets) > MAX_SHEETS:
            raise PayloadTooLargeError(f"Die Arbeitsmappe hat mehr als {MAX_SHEETS} Tabellenblätter.")
        for position, sheet in enumerate(workbook.worksheets):
            formula_cells = _formula_cells(formulas.worksheets[position], formula_scan) if formulas else {}
            table = _read_sheet(sheet, formula_cells, settings.max_rows_per_file, scan, budget)
            if table is not None:
                yield table
    finally:
        workbook.close()
        if formulas:
            formulas.close()


def _rows_of(sheet: Any, scan: CellBudget) -> Iterator[Sequence[Any]]:
    # The declared dimension is untrusted: "A1:XFD1048576" would create millions of empty cells.
    sheet.reset_dimensions()
    for row in sheet.iter_rows(max_row=EXCEL_MAX_ROW):
        scan.spend(max(1, len(row)))
        yield row


def _formula_cells(sheet: Any, scan: CellBudget) -> dict[int, list[tuple[int, str]]]:
    """Row number -> (column, coordinate) of every formula."""
    found: dict[int, list[tuple[int, str]]] = {}
    for row in _rows_of(sheet, scan):
        for cell in row:
            if cell.value is not None and cell.data_type == "f":
                found.setdefault(cell.row, []).append((cell.column, cell.coordinate))
    return found


def _read_sheet(
    sheet: Any,
    formula_cells: dict[int, list[tuple[int, str]]],
    max_rows: int,
    scan: CellBudget,
    budget: CellBudget,
) -> _Table | None:
    header: list[str] | None = None
    columns: list[str] = []
    errors: list[FileError] = []
    rows: list[ParsedRow] = []
    uncalculated: str | None = None
    for number, cells in enumerate(_rows_of(sheet, scan), start=1):
        for column, coordinate in formula_cells.get(number, ()):
            if uncalculated is None and (column > len(cells) or cells[column - 1].value is None):
                uncalculated = coordinate
        values = [_cell_text(cell) for cell in cells]
        while values and not (values[-1] or "").strip():
            values.pop()
        if not values:
            continue
        if header is None:
            header = [v or "" for v in values]
            columns, errors = _header(header)
            continue
        if len(rows) >= max_rows:
            raise _too_many_rows(max_rows)
        while len(columns) < len(values):  # values to the right of the header
            if len(columns) >= MAX_COLUMNS:
                raise _Unreadable(f"Die Tabelle hat mehr als {MAX_COLUMNS} Spalten.", "too_many_columns")
            columns.append(_unnamed(len(columns) + 1))
        rows.append(ParsedRow(number, dict(zip(columns, values, strict=False))))
    if header is None:
        return None
    budget.spend(len(rows) * len(columns))
    for parsed in rows:
        for name in columns:
            parsed.values.setdefault(name, None)
    if uncalculated:
        message = (
            f"Die Tabelle enthält Formeln ohne gespeichertes Ergebnis (zuerst in Zelle {uncalculated}). "
            "Bitte in der Tabellenkalkulation neu speichern oder als Werte einfügen."
        )
        errors.append({"code": "formula_without_value", "message_de": message})
    return _Table(str(sheet.title), columns, rows, errors)


def _cell_text(cell: Any) -> str | None:
    value = cell.value
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time() else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int):
        # A number format such as 0000000000 shows leading zeros that belong to the key.
        width = len(cell.number_format) if re.fullmatch(r"0+", cell.number_format or "") else 0
        return str(value).zfill(width)
    text = str(value)
    if not _storable(text):
        raise _Unreadable("Die Tabelle enthält nicht erlaubte Steuerzeichen.")
    return text
