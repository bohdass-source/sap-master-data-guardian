# Working on this repository

Independent portfolio app that checks SAP IS-U master data quality. German UI, English code and technical docs.

## Rules that are easy to break

- Snapshots are immutable. Corrections create a new snapshot. A database trigger rejects updates.
- Findings come from the deterministic rules engine only. Texts from a model explain findings, they never create or change them.
- Rule descriptions, evidence, logs and audit details never contain values of catalogue fields with `pii=True`.
- Resolve every object through `app/repositories/access.py`. Unknown and forbidden objects both answer 404.
- Enforce permissions in the API with `require(Permission.X)`. Hiding a button is not access control.
- `app/demo` must never import `app.quality`: the manifest is the independent oracle for the golden test.
- Never invent SAP table, field or API names. Cite a source in `docs/` or mark the statement as a simplification.
- Do not claim SAP certification, guaranteed migration or legal compliance. Do not write test results you did not run.

## Where things are

| Path | Content |
| --- | --- |
| `backend/app/domain` | field catalogue, enums, permissions, state machines. No I/O |
| `backend/app/quality`, `duplicate_detection`, `migration` | pure analysis on a `DatasetView` |
| `backend/app/services` | use cases, transactions, audit events |
| `backend/app/repositories` | access control and snapshots |
| `backend/app/api` | thin routers |
| `backend/app/demo` | synthetic data and defect manifest |
| `frontend/src/features` | one folder per page area |

A new catalogue field needs: `domain/catalog.py`, `models/master_data.py`, a migration, the generator, `frontend/src/types`.
A new rule needs: `quality/rules/`, `quality/registry.py`, `ai/templates.py`, tests (positive, negative, edge), the generator manifest and
`uv run python ../scripts/rules_doc.py`.

## Checks

```bash
docker compose -f docker-compose.test.yml up -d --wait
cd backend
export TEST_DATABASE_URL=postgresql+psycopg://guardian:guardian-test@localhost:55432/guardian_test
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run python ../scripts/generate_demo_data.py --check
uv run python ../scripts/rules_doc.py --check
cd ../frontend && npm run lint && npm run typecheck && npm run build
```
