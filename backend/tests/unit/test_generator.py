"""The synthetic data and its manifest, checked without the rules engine."""

import csv
import io
import json
import re
from collections import Counter
from datetime import date
from itertools import combinations, pairwise
from pathlib import Path
from typing import Any

import pytest
from app.demo import corruption, files
from app.demo.generator import DEFAULT_SEED, REFERENCE_DATE, generate_clean, generate_corrupted
from app.domain.catalog import CATALOG, FieldType, pii_fields
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, MarketObjectType
from rapidfuzz import fuzz

E = EntityType
EXPECTED_COUNTS = {
    E.BUSINESS_PARTNER: 500,
    E.CONTRACT_ACCOUNT: 550,
    E.CONTRACT: 600,
    E.CONNECTION_OBJECT: 400,
    E.PREMISE: 500,
    E.INSTALLATION: 550,
    E.DEVICE_LOCATION: 450,
    E.DEVICE: 550,
    E.POINT_OF_DELIVERY: 550,
    E.MARKET_LOCATION: 500,
    E.METERING_LOCATION: 550,
}

type Records = dict[EntityType, list[dict[str, Any]]]


@pytest.fixture(scope="module")
def clean() -> Records:
    return generate_clean(DEFAULT_SEED)


@pytest.fixture(scope="module")
def corrupted() -> tuple[Records, dict[str, Any]]:
    return generate_corrupted(DEFAULT_SEED)


def by_key(records: Records, entity_type: EntityType) -> dict[str, dict[str, Any]]:
    return {r[CATALOG[entity_type].key]: r for r in records[entity_type]}


def within(child: dict[str, Any], parent: dict[str, Any]) -> bool:
    end = date.max
    return bool(
        parent["valid_from"] <= child["valid_from"]
        and (child["valid_to"] or end) <= (parent["valid_to"] or end)
    )


# --- determinism ----------------------------------------------------------------------------------


def test_same_seed_gives_identical_files_and_another_seed_does_not() -> None:
    assert files.build_files(7) == files.build_files(7)
    assert files.build_files(7) != files.build_files(8)


def test_committed_files_are_up_to_date() -> None:
    assert files.differences(Path(__file__).resolve().parents[3] / "data") == []


def test_differences_reports_changed_missing_and_unexpected_files(tmp_path: Path) -> None:
    files.write_all(tmp_path)
    assert files.differences(tmp_path) == []
    (tmp_path / "synthetic/clean/contracts.csv").write_text("changed")
    (tmp_path / "synthetic/clean/premises.csv").unlink()
    (tmp_path / "synthetic/clean/other.csv").write_text("x")
    assert set(files.differences(tmp_path)) == {
        "missing: synthetic/clean/premises.csv",
        "differs: synthetic/clean/contracts.csv",
        "unexpected: synthetic/clean/other.csv",
    }


# --- structure of the clean data ------------------------------------------------------------------


def test_record_counts(clean: Records) -> None:
    assert {et: len(clean[et]) for et in EXPECTED_COUNTS} == EXPECTED_COUNTS
    assert set(clean) == set(EntityType)


@pytest.mark.parametrize("corrupted_data", [False, True])
def test_records_match_the_catalogue(corrupted_data: bool) -> None:
    """Even corrupted records can be stored: the defects are for the rules, not for the import."""
    records = generate_corrupted()[0] if corrupted_data else generate_clean()
    python_types = {FieldType.DATE: date, FieldType.INTEGER: int}
    for entity_type, rows in records.items():
        definition = CATALOG[entity_type]
        keys = [row[definition.key] for row in rows]
        assert len(keys) == len(set(keys))
        assert keys == sorted(keys)
        for row in rows:
            assert tuple(row) == definition.field_names
            for field in definition.fields:
                value = row[field.name]
                if value is None:
                    continue
                assert isinstance(value, python_types.get(field.type, str)), field.name
                if field.type is FieldType.ENUM:
                    assert value in field.enum_values
                if isinstance(value, str):
                    assert len(value) <= field.max_length


def test_all_references_resolve(clean: Records) -> None:
    for entity_type, rows in clean.items():
        for field in CATALOG[entity_type].references:
            assert field.ref is not None
            known = by_key(clean, field.ref)
            assert all(row[field.name] in known for row in rows), (entity_type, field.name)
    targets = {MarketObjectType.MALO: E.MARKET_LOCATION, MarketObjectType.MELO: E.METERING_LOCATION}
    for row in clean[E.POD_ASSIGNMENT]:
        assert row["market_object_key"] in by_key(clean, targets[row["market_object_type"]])


def test_no_record_is_isolated(clean: Records) -> None:
    def used(entity_type: EntityType, field: str) -> set[str]:
        return {row[field] for row in clean[entity_type]}

    for child, field, parent in (
        (E.CONTRACT_ACCOUNT, "partner_number", E.BUSINESS_PARTNER),
        (E.CONTRACT, "account_number", E.CONTRACT_ACCOUNT),
        (E.PREMISE, "connection_object_number", E.CONNECTION_OBJECT),
        (E.INSTALLATION, "premise_number", E.PREMISE),
        (E.POD_ASSIGNMENT, "pod_key", E.POINT_OF_DELIVERY),
        (E.LOCATION_ASSIGNMENT, "malo_key", E.MARKET_LOCATION),
        (E.LOCATION_ASSIGNMENT, "melo_key", E.METERING_LOCATION),
        (E.DEVICE, "device_location_number", E.DEVICE_LOCATION),
    ):
        assert used(child, field) == set(by_key(clean, parent)), (child, field)


def test_divisions_validity_and_sites_agree(clean: Records) -> None:
    installations = by_key(clean, E.INSTALLATION)
    premises = by_key(clean, E.PREMISE)
    locations = by_key(clean, E.DEVICE_LOCATION)
    for child in (E.CONTRACT, E.DEVICE, E.POINT_OF_DELIVERY):
        for row in clean[child]:
            installation = installations[row["installation_number"]]
            assert row["division"] == installation["division"]
            assert within(row, installation)
    for device in clean[E.DEVICE]:
        premise = premises[installations[device["installation_number"]]["premise_number"]]
        location = locations[device["device_location_number"]]
        assert location["connection_object_number"] == premise["connection_object_number"]
    malos, melos = by_key(clean, E.MARKET_LOCATION), by_key(clean, E.METERING_LOCATION)
    for row in clean[E.LOCATION_ASSIGNMENT]:
        malo, melo = malos[row["malo_key"]], melos[row["melo_key"]]
        assert malo["division"] == melo["division"]
        assert within(row, malo)
        assert within(row, melo)


def test_contracts_of_an_installation_never_overlap(clean: Records) -> None:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for contract in clean[E.CONTRACT]:
        grouped.setdefault(contract["installation_number"], []).append(contract)
    assert Counter(len(g) for g in grouped.values()) == {1: 400, 2: 100}
    for contracts in grouped.values():
        contracts.sort(key=lambda c: c["valid_from"])
        for earlier, later in pairwise(contracts):
            assert earlier["valid_to"] is not None
            assert earlier["valid_to"] < later["valid_from"]


def test_market_and_metering_locations_are_not_one_to_one(clean: Records) -> None:
    per_malo = Counter(a["malo_key"] for a in clean[E.LOCATION_ASSIGNMENT])
    per_melo = Counter(a["melo_key"] for a in clean[E.LOCATION_ASSIGNMENT])
    assert sum(1 for n in per_malo.values() if n == 2) == 60
    assert sum(1 for n in per_melo.values() if n == 2) == 10


def test_identifiers_are_unique_and_well_formed(clean: Records) -> None:
    malo_ids = [r["malo_id"] for r in clean[E.MARKET_LOCATION]]
    melo_ids = [r["melo_id"] for r in clean[E.METERING_LOCATION]]
    assert all(re.fullmatch(r"[1-9][0-9]{10}", v) for v in malo_ids)
    assert all(re.fullmatch(r"DE[0-9A-Z]{31}", v) for v in melo_ids)
    serials = [r["serial_number"] for r in clean[E.DEVICE]]
    for values in (malo_ids, melo_ids, serials):
        assert len(values) == len(set(values))


def test_personal_data_is_recognisably_fictional(corrupted: tuple[Records, dict[str, Any]]) -> None:
    for partner in corrupted[0][E.BUSINESS_PARTNER]:
        assert partner["email"] is None or partner["email"].endswith(".example")
        assert partner["phone"] is None or partner["phone"].startswith("+49 000 ")
        assert partner["postal_code"] in (None, "123", "0O1O1", "1234 AB") or partner[
            "postal_code"
        ].startswith("00")


def test_clean_partners_and_addresses_are_clearly_different(clean: Records) -> None:
    def address(row: dict[str, Any]) -> tuple[Any, ...]:
        return row["street"], row["house_number"], row["postal_code"]

    for entity_type in (E.BUSINESS_PARTNER, E.CONNECTION_OBJECT):
        rows = clean[entity_type]
        assert len({address(r) for r in rows}) == len(rows)
    names = [
        (r["postal_code"], r["organization_name"] or f"{r['last_name']} {r['first_name']}")
        for r in clean[E.BUSINESS_PARTNER]
    ]
    for (code_a, a), (code_b, b) in combinations(names, 2):
        if code_a == code_b:
            assert fuzz.ratio(a.lower(), b.lower()) < 85, (a, b)


# --- manifest -------------------------------------------------------------------------------------


def test_manifest_covers_every_rule_with_several_findings(
    corrupted: tuple[Records, dict[str, Any]],
) -> None:
    _, manifest = corrupted
    counts = Counter(f["rule_code"] for f in manifest["expected_findings"])
    assert set(counts) == {f"DQ-{n:03d}" for n in range(1, 21)}
    assert min(counts.values()) >= 5
    assert manifest["expected_counts"] == dict(counts)
    assert manifest["seed"] == DEFAULT_SEED
    assert manifest["reference_date"] == REFERENCE_DATE.isoformat()


def test_manifest_refers_to_existing_records_and_defects(
    corrupted: tuple[Records, dict[str, Any]],
) -> None:
    records, manifest = corrupted
    assert manifest["record_counts"] == {et.value: len(rows) for et, rows in records.items()}
    known = {et.value: by_key(records, et) for et in EntityType}
    defects = {d["defect_id"]: d for d in manifest["defects"]}
    assert len(defects) == len(manifest["defects"])

    seen = set()
    for finding in manifest["expected_findings"]:
        assert finding["entity_id"] in known[finding["entity_type"]]
        assert finding["field"] is None or finding["field"] in CATALOG[finding["entity_type"]].field_names
        assert finding["caused_by"] in defects
        identity = tuple(
            finding.get(k) for k in ("rule_code", "entity_type", "entity_id", "field", "discriminator")
        )
        assert identity not in seen
        seen.add(identity)
    assert {f["caused_by"] for f in manifest["expected_findings"]} | {
        p["caused_by"] for p in manifest["expected_duplicate_pairs"]
    } == set(defects), "every defect has an effect"

    for pair in manifest["expected_duplicate_pairs"]:
        assert pair["key_a"] < pair["key_b"]
        assert {pair["key_a"], pair["key_b"]} <= set(known[pair["entity_type"]])
    pairs = Counter(p["entity_type"] for p in manifest["expected_duplicate_pairs"])
    assert pairs["business_partners"] >= 12
    assert pairs["connection_objects"] == 3


def test_blank_findings_point_to_blank_fields(corrupted: tuple[Records, dict[str, Any]]) -> None:
    records, manifest = corrupted
    for finding in manifest["expected_findings"]:
        if finding["rule_code"] in ("DQ-001", "DQ-017", "DQ-020"):
            entity_type = EntityType(finding["entity_type"])
            assert is_blank(by_key(records, entity_type)[finding["entity_id"]][finding["field"]])


def test_manifest_contains_no_personal_values(corrupted: tuple[Records, dict[str, Any]]) -> None:
    _, manifest = corrupted
    for defect in manifest["defects"]:
        if defect["field"] in pii_fields(EntityType(defect["entity_type"])):
            assert "value" not in defect["change"]


def test_generator_does_not_depend_on_the_rules_engine() -> None:
    for path in Path(corruption.__file__).parent.glob("*.py"):
        assert not re.search(r"^\s*(from|import) app\.(quality|duplicate_detection)", path.read_text(), re.M)


# --- files ----------------------------------------------------------------------------------------


def test_csv_files_keep_leading_zeros_and_umlauts(clean: Records) -> None:
    content = files.to_csv(E.BUSINESS_PARTNER, clean[E.BUSINESS_PARTNER])
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) == 500
    assert rows[0]["partner_number"] == "0010000001"
    assert any("ö" in r["city"] for r in rows)


def test_manifest_file_is_valid_json() -> None:
    content = files.build_files()[files.MANIFEST_PATH]
    assert json.loads(content)["generator_version"]
