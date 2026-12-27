"""Run the demo against a running stack: log in, upload, assess, compare with the manifest, report.

cd backend && uv run python ../scripts/seed_demo.py [--api URL] [--origin URL] [--name NAME] [--out DIR]

Uses the public HTTP API only. The password comes from DEMO_PASSWORD or the .env file next to
docker-compose.yml. Exit code 1 if the findings differ from data/expected_findings/manifest.json.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
READINESS_DE = {
    "not_assessed": "Nicht bewertet",
    "assessment_in_progress": "Prüfung läuft",
    "requires_remediation": "Nacharbeit erforderlich",
    "ready_for_technical_review": "Bereit für technische Prüfung",
}


def demo_password() -> str:
    if value := os.environ.get("DEMO_PASSWORD"):
        return value
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text("utf-8").splitlines():
            if line.startswith("DEMO_PASSWORD="):
                return line.partition("=")[2].strip()
    sys.exit("Set DEMO_PASSWORD or create .env (see .env.example).")


def checked(response: httpx.Response) -> Any:
    if response.is_error:
        sys.exit(
            f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text}"
        )
    return response.json()


def all_pages(api: httpx.Client, path: str, **params: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    while True:
        page = checked(api.get(path, params={**params, "page": len(items) // 100 + 1, "page_size": 100}))
        items += page["items"]
        if not page["items"] or len(items) >= page["total"]:
            return items


def upload(api: httpx.Client, name: str) -> dict[str, Any]:
    paths = sorted((DATA / "synthetic" / "corrupted").glob("*.csv"))
    files = [("files", (path.name, path.read_bytes(), "text/csv")) for path in paths]
    job = checked(api.post("/imports", files=files, data={"dataset_name": name}))
    print(f"Import geprüft: {job['valid_count']} gültige, {job['rejected_count']} abgelehnte Zeilen")
    return checked(api.post(f"/imports/{job['id']}/commit", json={"label": "Demo"}))


def share(api: httpx.Client, dataset_id: str) -> None:
    """Without this only the owner, consultants, administrators and auditors would see the data."""
    names = ("steward", "reviewer", "employee")
    ids = [u["id"] for u in checked(api.get("/users")) if u["username"] in names]
    checked(api.put(f"/datasets/{dataset_id}/access", json={"user_ids": ids}))
    print(f"Freigegeben für {len(ids)} weitere Personen")


def assess(api: httpx.Client, snapshot_id: str, manifest: dict[str, Any]) -> dict[str, Any]:
    profile = next(p for p in checked(api.get("/profiles")) if p["code"] == manifest["profile"])
    payload = {
        "snapshot_id": snapshot_id,
        "profile_id": profile["id"],
        "as_of_date": manifest["reference_date"],
    }
    run = checked(api.post("/assessments", json=payload))
    deadline = time.monotonic() + 180
    while run["status"] not in ("completed", "failed"):
        if time.monotonic() > deadline:
            sys.exit("Timeout: is the worker running?")
        time.sleep(1)
        run = checked(api.get(f"/assessments/{run['id']}"))
    if run["status"] == "failed":
        sys.exit(f"Assessment failed: {run['error_message']}")
    return checked(api.get(f"/assessments/{run['id']}"))


def compare(api: httpx.Client, run_id: str, manifest: dict[str, Any]) -> bool:
    fields = ("rule_code", "entity_type", "entity_id", "field")
    issues = all_pages(api, "/quality/issues", run_id=run_id)
    found = Counter(tuple(i[f] for f in fields) for i in issues)
    expected = Counter(tuple(f.get(k) for k in fields) for f in manifest["expected_findings"])
    pairs = {(d["key_a"], d["key_b"]) for d in all_pages(api, "/duplicates", run_id=run_id)}
    expected_pairs = {(p["key_a"], p["key_b"]) for p in manifest["expected_duplicate_pairs"]}

    by_rule = Counter(key[0] for key in found.elements())
    print("\nRegel    erwartet  gefunden")
    for code, count in sorted(manifest["expected_counts"].items()):
        print(f"{code}  {count:8}  {by_rule[code]:8}")
    missing, extra = expected - found, found - expected
    print(f"Befunde gesamt: {expected.total()} erwartet, {found.total()} gefunden")
    print(f"  fehlend {missing.total()}, zusätzlich {extra.total()}")
    print(f"Dublettenpaare: {len(expected_pairs)} erwartet, {len(pairs)} gefunden")
    return not missing and not extra and pairs == expected_pairs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--api", default="http://localhost:8010")
    parser.add_argument("--origin", default="http://localhost:3000", help="must be in ALLOWED_ORIGINS")
    parser.add_argument("--name", default="Nordlicht Energie Demo GmbH")
    parser.add_argument("--out", type=Path, default=ROOT / "reports", help="target for the report")
    args = parser.parse_args()
    manifest = json.loads((DATA / "expected_findings" / "manifest.json").read_text("utf-8"))

    with httpx.Client(base_url=f"{args.api}/api/v1", headers={"Origin": args.origin}, timeout=120) as api:
        credentials = {"username": "consultant", "password": demo_password()}
        session = checked(api.post("/auth/login", json=credentials))
        api.headers["X-CSRF-Token"] = session["csrf_token"]

        job = upload(api, args.name)
        share(api, job["dataset_id"])
        run = assess(api, job["snapshot_id"], manifest)
        matches = compare(api, run["id"], manifest)

        metrics = run["metrics"]
        print("\nDatenqualitätsprüfung abgeschlossen")
        print(f"  Datensätze              {metrics['total_records']}")
        print(f"  davon mit Befund        {metrics['invalid_records']}")
        print(f"  blockierende Befunde    {metrics['blocking_issues']}")
        print(f"  Vollständigkeit         {metrics['completeness_percent']} %")
        print(f"  Readiness-Score         {run['score']}")
        print(f"  Status                  {READINESS_DE[run['readiness_status']]}")
        print(f"  Laufzeit der Prüfung    {metrics['duration_ms']} ms")

        payload = {"report_type": "data_quality_report", "report_format": "html", "run_id": run["id"]}
        report = checked(api.post("/reports/generate", json=payload))
        args.out.mkdir(parents=True, exist_ok=True)
        target = args.out / Path(report["filename"]).name
        target.write_bytes(api.get(f"/reports/{report['id']}/download").raise_for_status().content)
        print(f"\nBericht: {target}")
        api.post("/auth/logout")
    print("Ergebnis stimmt mit dem Manifest überein." if matches else "ABWEICHUNG vom Manifest.")
    return 0 if matches else 1


if __name__ == "__main__":
    sys.exit(main())
