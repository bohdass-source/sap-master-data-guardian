"""Generate docs/data-quality-rules.md from the rule registry, so that both cannot drift apart.

cd backend && uv run python ../scripts/rules_doc.py [--check]
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.catalog import CATALOG  # noqa: E402
from app.domain.enums import EntityType  # noqa: E402
from app.domain.labels import CATEGORY_DE, SEVERITY_DE  # noqa: E402
from app.quality.registry import RULES  # noqa: E402

TARGET = ROOT / "docs" / "data-quality-rules.md"
INTRO = """# Data quality rules

Generated from `backend/app/quality/registry.py` by `scripts/rules_doc.py`. Do not edit by hand.

Rules are deterministic. Severity, activation and configuration can be changed in *Einstellungen*.
Every change of severity or configuration creates a new rule version, and findings keep a reference to
the version that produced them. Severities are proposals of this project, not an SAP or regulatory
classification.

"""


def render() -> str:
    lines = [INTRO, "| Rule | Name | Category | Severity | Active |", "| --- | --- | --- | --- | --- |"]
    for code, rule in RULES.items():
        active = "yes" if rule.enabled_by_default else "no"
        cells = (code, rule.name_de, CATEGORY_DE[rule.category], SEVERITY_DE[rule.severity], active)
        lines.append(f"| {' | '.join(cells)} |")
    for code, rule in RULES.items():
        everything = len(rule.entity_types) == len(EntityType)
        entities = "alle" if everything else ", ".join(CATALOG[e].label_de_plural for e in rule.entity_types)
        lines += ["", f"## {code} {rule.name_de}", "", rule.description_de, ""]
        lines += [f"- **Datenobjekte:** {entities}", f"- **Vorgehen:** {rule.remediation_guidance}"]
        if rule.default_config:
            config = json.dumps(dict(rule.default_config), ensure_ascii=False, indent=2, default=list)
            lines += ["", "Default configuration:", "", "```json", config, "```"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail when the committed file is outdated")
    content = render()
    if parser.parse_args().check:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != content:
            print("docs/data-quality-rules.md is outdated. Run scripts/rules_doc.py.")
            return 1
        return 0
    TARGET.write_text(content, encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
