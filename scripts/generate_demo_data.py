"""Generate the synthetic demo data below data/ (or check that it is up to date).

cd backend && uv run python ../scripts/generate_demo_data.py [--seed N] [--out DIR] [--check]
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.demo.files import differences, write_all  # noqa: E402
from app.demo.generator import DEFAULT_SEED  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the fictional demo master data.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=ROOT / "data", help="target directory (default: data/)")
    parser.add_argument("--check", action="store_true", help="compare only; exit code 1 on differences")
    args = parser.parse_args()

    if args.check:
        problems = differences(args.out, args.seed)
        for problem in problems:
            print(problem, file=sys.stderr)
        print("Demo data is up to date." if not problems else "Run scripts/generate_demo_data.py again.")
        return 1 if problems else 0

    for path in write_all(args.out, args.seed):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
