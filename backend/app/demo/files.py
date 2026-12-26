"""Writes the synthetic data sets to disk (CSV, one XLSX workbook, JSON manifest)."""

import csv
import io
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from app.demo.generator import DEFAULT_SEED, generate_clean, generate_corrupted
from app.domain.catalog import CATALOG
from app.domain.enums import EntityType

WORKBOOK_PATH = "synthetic/corrupted/stammdaten_corrupted.xlsx"
MANIFEST_PATH = "expected_findings/manifest.json"


def to_csv(entity_type: EntityType, rows: Sequence[Mapping[str, Any]]) -> bytes:
    """Semicolon and BOM, so that a German Excel opens the file correctly. Dates are ISO."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
    names = CATALOG[entity_type].field_names
    writer.writerow(names)
    for row in rows:
        writer.writerow(["" if row[n] is None else row[n] for n in names])
    return buffer.getvalue().encode("utf-8-sig")


def sheet_title(entity_type: EntityType) -> str:
    """German label without the characters Excel forbids, cut to its limit of 31 characters."""
    return CATALOG[entity_type].label_de_plural.replace("/", "-")[:31]


def write_workbook(path: Path, records: Mapping[EntityType, Sequence[Mapping[str, Any]]]) -> None:
    """German sheet names, German headers and real date cells, unlike the technical CSV files."""
    workbook = Workbook(write_only=True)
    for entity_type, rows in records.items():
        definition = CATALOG[entity_type]
        sheet = workbook.create_sheet(sheet_title(entity_type))
        sheet.append([f.label_de for f in definition.fields])
        for row in rows:
            sheet.append([row[n] for n in definition.field_names])
    workbook.save(path)


def build_files(seed: int = DEFAULT_SEED) -> dict[str, bytes]:
    """All files with reproducible content: relative path -> bytes (the workbook is not one of them)."""
    clean = generate_clean(seed)
    corrupted, manifest = generate_corrupted(seed)
    files = {
        f"synthetic/{name}/{entity_type.value}.csv": to_csv(entity_type, rows)
        for name, records in (("clean", clean), ("corrupted", corrupted))
        for entity_type, rows in records.items()
    }
    files[MANIFEST_PATH] = (json.dumps(manifest, ensure_ascii=False, indent=1) + "\n").encode()
    return files


def write_all(target: Path, seed: int = DEFAULT_SEED) -> list[Path]:
    written = []
    for relative, content in build_files(seed).items():
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        written.append(path)
    workbook = target / WORKBOOK_PATH
    write_workbook(workbook, generate_corrupted(seed)[0])
    return [*written, workbook]


def differences(target: Path, seed: int = DEFAULT_SEED) -> list[str]:
    """Problems between the files on disk and freshly generated ones; empty when they match."""
    expected = build_files(seed)
    problems = []
    for relative, content in expected.items():
        path = target / relative
        if not path.is_file():
            problems.append(f"missing: {relative}")
        elif path.read_bytes() != content:
            problems.append(f"differs: {relative}")
    if not (target / WORKBOOK_PATH).is_file():
        problems.append(f"missing: {WORKBOOK_PATH}")
    for path in sorted((target / "synthetic").glob("*/*.csv")):
        relative = path.relative_to(target).as_posix()
        if relative not in expected:
            problems.append(f"unexpected: {relative}")
    return problems
