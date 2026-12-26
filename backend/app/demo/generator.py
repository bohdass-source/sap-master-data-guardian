"""Deterministic synthetic master data (public interface of app.demo).

Same seed and generator version -> same records, byte for byte. No wall clock, no database.
All persons, companies, places and codes are invented, see app.demo.pools.
"""

from collections import Counter
from datetime import date
from typing import Any

from app.demo.clean import build_clean, sort_records
from app.demo.corruption import inject_defects
from app.domain.enums import EntityType

DEFAULT_SEED = 20260101
REFERENCE_DATE = date(2026, 1, 1)  # `as_of` for assessments of the synthetic data
GENERATOR_VERSION = "1.0.0"
EXPECTED_PROFILE = "selected_master_data_transfer"

type Records = dict[EntityType, list[dict[str, Any]]]


def generate_clean(seed: int = DEFAULT_SEED) -> Records:
    return build_clean(seed).records


def generate_corrupted(seed: int = DEFAULT_SEED) -> tuple[Records, dict[str, Any]]:
    """Return the corrupted records and the manifest with the complete expected results."""
    baseline = build_clean(seed)
    injected = inject_defects(baseline)
    sort_records(baseline.records)

    findings = sorted(
        injected.findings,
        key=lambda f: (
            f["rule_code"], f["entity_type"], f["entity_id"], f["field"] or "", f.get("discriminator", "")
        ),
    )  # fmt: skip
    manifest = {
        "description": (
            "Expected results for the synthetic corrupted data set, derived from the injected defects "
            "(independent of the rules engine). All data is fictional."
        ),
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "reference_date": REFERENCE_DATE.isoformat(),
        "profile": EXPECTED_PROFILE,
        "record_counts": {et.value: len(rows) for et, rows in baseline.records.items()},
        "expected_counts": dict(sorted(Counter(f["rule_code"] for f in findings).items())),
        "defects": injected.defects,
        "expected_findings": findings,
        "expected_duplicate_pairs": injected.pairs,
        "controls": injected.controls,
    }
    return baseline.records, manifest
