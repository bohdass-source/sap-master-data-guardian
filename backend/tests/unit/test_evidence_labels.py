"""Every piece of evidence the rules produce has a German label and a readable value."""

import re
from pathlib import Path

from app.demo.generator import REFERENCE_DATE, generate_corrupted
from app.domain.catalog import CATALOG
from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType
from app.domain.labels import EVIDENCE_KEY_DE
from app.duplicate_detection.engine import DuplicateOptions, find_duplicates
from app.migration.builtin_profiles import BUILTIN_PROFILES
from app.quality.engine import run_rules
from app.quality.registry import RULES
from app.quality.types import ActiveRule
from app.services.ai_assistant import evidence_label, evidence_text

PROFILE = next(p.configuration for p in BUILTIN_PROFILES if p.code == "selected_master_data_transfer")
FRONTEND = Path(__file__).resolve().parents[3] / "frontend/src/features/issues/evidence.tsx"


def _evidence() -> list[tuple[EntityType, str, object]]:
    view = DatasetView(generate_corrupted()[0])
    pairs = find_duplicates(view, DuplicateOptions()).pairs
    rules = [ActiveRule(d, d.severity, d.default_config) for d in RULES.values()]
    return [
        (finding.entity_type, key, value)
        for result in run_rules(view, rules, PROFILE, REFERENCE_DATE, pairs)
        for finding in result.findings
        for key, value in finding.evidence.items()
        if not isinstance(value, dict)
    ]


def test_all_evidence_is_readable() -> None:
    items = _evidence()
    assert len(items) > 300
    for entity_type, key, value in items:
        assert key in EVIDENCE_KEY_DE or key in CATALOG[entity_type].field_names, key
        assert "_" not in evidence_label(entity_type, key)
        text = evidence_text(entity_type, key, value)
        assert text not in ("True", "False"), key
        assert not re.search(r"[a-z]_[a-z]|\d{4}-\d{2}-\d{2}", text), f"{key}: {text}"


def test_frontend_has_the_same_evidence_keys() -> None:
    source = FRONTEND.read_text("utf-8")
    block = source.split("const KEY_LABELS", 1)[1].split("};", 1)[0]
    assert set(re.findall(r"^  (\w+): ", block, re.MULTILINE)) == set(EVIDENCE_KEY_DE)
