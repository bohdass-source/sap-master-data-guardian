"""Protection against CSV/Excel formula injection (used by every CSV and XLSX export)."""

from typing import Any

_FORMULA_START = ("=", "+", "-", "@")
_CONTROL_START = ("\t", "\r", "\n")


def escape_cell(value: Any) -> Any:
    """Prefix strings that a spreadsheet could run as a formula with an apostrophe.

    Leading whitespace is ignored because spreadsheets trim it before they interpret a cell.
    Numbers, dates and None are returned unchanged.
    """
    if not isinstance(value, str):
        return value
    if value.startswith(_CONTROL_START) or value.lstrip().startswith(_FORMULA_START):
        return "'" + value
    return value
