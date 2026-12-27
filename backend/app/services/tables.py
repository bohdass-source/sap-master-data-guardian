"""Render tabular content as CSV, XLSX, JSON or a printable HTML page.

Every output carries the export notice. Text cells are neutralised against formula injection.
"""

import csv
import html
import io
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from app.schemas.reports import EXPORT_NOTICE
from app.services.csv_safety import escape_cell


@dataclass(frozen=True, slots=True)
class Table:
    name: str  # sheet name, JSON key, CSV file name
    title: str
    headers: Sequence[str]
    rows: Sequence[Sequence[Any]]


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def _csv_value(value: Any) -> Any:
    """Yes/no and decimal comma as in the application; dates stay ISO so that they sort."""
    if isinstance(value, bool):
        return "Ja" if value else "Nein"
    if isinstance(value, float):
        return str(value).replace(".", ",")
    return _plain(value)


def to_csv(table: Table, *, notice: bool = True) -> bytes:
    """Semicolon and BOM: opens correctly in a German Excel."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    if notice:
        writer.writerow([f"# {EXPORT_NOTICE}"])
    writer.writerow([escape_cell(h) for h in table.headers])
    writer.writerows([escape_cell(_csv_value(v)) for v in row] for row in table.rows)
    return buffer.getvalue().encode("utf-8-sig")


def to_xlsx(tables: Sequence[Table], info: Sequence[tuple[str, Any]]) -> bytes:
    workbook = Workbook(write_only=True)
    bold = Font(bold=True)

    def add_sheet(name: str, header: Sequence[str] | None, rows: Sequence[Sequence[Any]]) -> None:
        sheet = workbook.create_sheet(name[:31])

        def cell(value: Any, *, strong: bool = False) -> Any:
            if isinstance(value, bool):
                value = _csv_value(value)
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", escape_cell(value))
            made = WriteOnlyCell(sheet, value=value)
            if isinstance(value, str):
                made.data_type = "s"  # never let openpyxl store text as a formula
            elif isinstance(value, date):
                made.number_format = "DD.MM.YYYY"
            if strong:
                made.font = bold
            return made

        if header:
            sheet.freeze_panes = "A2"
            sheet.append([cell(h, strong=True) for h in header])
        for row in rows:
            sheet.append([cell(v) for v in row])

    add_sheet("Hinweise", None, [(EXPORT_NOTICE,), *info])
    for table in tables:
        add_sheet(table.name, table.headers, table.rows)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def to_json(tables: Sequence[Table], info: Sequence[tuple[str, Any]]) -> bytes:
    content = {
        "notice": EXPORT_NOTICE,
        "info": {k: _plain(v) for k, v in info},
        "tables": {
            t.name: [dict(zip(t.headers, map(_plain, r), strict=True)) for r in t.rows] for t in tables
        },
    }
    return json.dumps(content, ensure_ascii=False, indent=2).encode()


_STYLE = """
:root{--ink:#14232b;--muted:#54646c;--line:#d5dcdc;--accent:#0f6b5c}
*{box-sizing:border-box}
body{font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);max-width:1080px;margin:32px auto;padding:0 24px}
h1{font-size:26px;line-height:1.2;margin:0 0 4px}h2{font-size:17px;margin:32px 0 8px}
.notice{border:1px solid var(--line);border-left:4px solid var(--accent);padding:8px 12px;color:var(--muted)}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 24px}dt{color:var(--muted)}dd{margin:0}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;vertical-align:top;padding:5px 10px 5px 0;border-bottom:1px solid var(--line)}
th{font-weight:600}td.n{text-align:right}
@media print{body{margin:0;max-width:none;font-size:11px}tr{break-inside:avoid}thead{display:table-header-group}}
"""


def format_de(value: Any) -> str:
    if value is None:
        return "–"
    if isinstance(value, bool):
        return "Ja" if value else "Nein"
    if isinstance(value, float):
        return f"{value:.1f}".replace(".", ",")
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    return str(value)


def to_html(title: str, lead: str, info: Sequence[tuple[str, Any]], tables: Sequence[Table]) -> bytes:
    def e(value: Any) -> str:
        return html.escape(format_de(value))

    def td(value: Any) -> str:
        number = isinstance(value, int | float) and not isinstance(value, bool)
        return f"<td class=n>{e(value)}</td>" if number else f"<td>{e(value)}</td>"

    parts = [
        '<!doctype html><html lang="de"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        # The file is opened locally: no scripts, no external requests.
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>{e(title)}</title><style>{_STYLE}</style></head><body>",
        f"<h1>{e(title)}</h1><p>{e(lead)}</p><p class=notice>{e(EXPORT_NOTICE)}</p>",
        "<dl>" + "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in info) + "</dl>",
    ]
    for table in tables:
        head = "".join(f"<th scope=col>{e(h)}</th>" for h in table.headers)
        body = "".join("<tr>" + "".join(td(v) for v in row) + "</tr>" for row in table.rows)
        empty = "" if table.rows else "<p>Keine Einträge.</p>"
        parts.append(
            f"<h2>{e(table.title)}</h2><div class=wrap><table><thead><tr>{head}</tr></thead>"
            f"<tbody>{body}</tbody></table></div>{empty}"
        )
    parts.append("</body></html>")
    return "".join(parts).encode()
