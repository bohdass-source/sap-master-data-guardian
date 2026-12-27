# SAP Master Data Guardian

Checks the quality of SAP IS-U master data and shows whether a data set meets the conditions of a migration profile.
The user interface is German; code and technical documentation are English.

> Independent portfolio project with synthetic data. Not a product of SAP SE, not certified by SAP, never connected to a real SAP system.
> It prepares a migration decision. It does not guarantee a migration and does not replace consultants.

![Overview after an assessment](docs/screenshots/overview.png)

## The problem

Before a German utility moves IS-U data to a new system, somebody has to know which records are broken: contracts without an
installation, meters that belong to nothing, the same customer twice, a Marktlokations-ID with a typing error. Spreadsheets lose the
original state, the reasons and the approvals.

This application imports extracts into immutable versions, applies 21 documented rules, lets people decide with a four-eyes check, and
explains why a data set is or is not ready for the next step.

## What it does

| Area | Content |
| --- | --- |
| Import | CSV, XLSX and JSON with preview, column mapping, error list and atomic commit; a local mock source; a configurable read-only S/4HANA adapter |
| Rules | DQ-001 to DQ-021: completeness, validity, references, uniqueness, consistency, timeliness ([list](docs/data-quality-rules.md)) |
| Duplicates | normalisation, phonetic blocking and fuzzy comparison with reasons; people decide, nothing is merged |
| Corrections | for a finding or for any record in the table: proposal, approval by a second person, new version, new assessment |
| Readiness | four profiles, weighted score with visible formula, blocking reasons independent of the score ([details](docs/migration-readiness.md)) |
| Assistant | explains stored findings; offline templates by default, Ollama or OpenAI optional; never creates or changes findings |
| Reports | quality report, findings, mapping, data export as CSV, XLSX, JSON and partly HTML |
| Control | six roles checked on the server, masked personal data, append-only audit log |

## Quick start

Requires Docker with Compose.

```bash
cp .env.example .env
```

Set `POSTGRES_PASSWORD`, `SECRET_KEY` (for example `openssl rand -hex 32`) and `DEMO_PASSWORD` in `.env`. Then:

```bash
docker compose up -d --build --wait
```

Open <http://localhost:3000> and sign in as `consultant` with your `DEMO_PASSWORD`. Further demo users: `admin`, `steward`, `reviewer`,
`auditor`, `employee` (read only). They exist only when `SEED_DEMO=true`, and production mode refuses to start with them.

Load data under **Datenimport → Synthetische Daten mit Fehlern**, or run the complete demo from the command line
(needs [uv](https://docs.astral.sh/uv/)):

```bash
cd backend && uv run python ../scripts/seed_demo.py
```

The script uploads the files through the API, starts an assessment, compares the result with the manifest and saves the German quality
report in `reports/`.

## Expected and detected defects

The generator builds a clean data set, injects defects and writes down what has to be found. It never imports the rules, so both sides are
independent. Result of `scripts/seed_demo.py` against the running stack (seed 20260101, reference date 01.01.2026):

| Rule | Check | Expected | Detected |
| --- | --- | ---: | ---: |
| DQ-001 | Pflichtangaben zum Geschäftspartner | 9 | 9 |
| DQ-002 | Mögliche Dubletten bei Geschäftspartnern | 14 | 14 |
| DQ-003 | Vertragskonto: gültige Referenz auf Geschäftspartner | 8 | 8 |
| DQ-004 | Vertrag: gültige Referenz auf Vertragskonto | 7 | 7 |
| DQ-005 | Vertrag: gültige Referenz auf Anlage | 6 | 6 |
| DQ-006 | Vertragslaufzeit | 7 | 7 |
| DQ-007 | Überlappende Verträge je Anlage | 8 | 8 |
| DQ-008 | Geräteplatz: gültige Referenz auf Anschlussobjekt | 6 | 6 |
| DQ-009 | Verbrauchsstelle: gültige Referenz auf Anschlussobjekt | 6 | 6 |
| DQ-010 | Anlage: gültige Referenz auf Verbrauchsstelle | 7 | 7 |
| DQ-011 | Widersprüche bei Geräten | 12 | 12 |
| DQ-012 | Format und Prüfziffer der Marktlokations-ID | 10 | 10 |
| DQ-013 | Eindeutige Marktlokations-ID | 7 | 7 |
| DQ-014 | Zuordnung von Markt- und Messlokationen | 18 | 18 |
| DQ-015 | Widersprüchliche Sparten | 22 | 22 |
| DQ-016 | Vollständige Adressen | 16 | 16 |
| DQ-017 | Pflichtangaben zum Gerät | 10 | 10 |
| DQ-018 | Gültigkeitszeiträume | 18 | 18 |
| DQ-019 | Verwaiste und isolierte Datensätze | 56 | 56 |
| DQ-020 | Pflichtfelder des Migrationsprofils | 18 | 18 |
| **Total** | | **265** | **265** |

No finding was missing and none was additional. All 17 expected duplicate pairs were found. DQ-021 (outdated records) is not active in the
profile of the demo and is covered by unit tests.

| Metric | Value |
| --- | ---: |
| Records | 6,859 |
| Faulty records (possible duplicates, DQ-002, are not counted) | 250 |
| Blocking findings | 51 |
| Completeness of required fields | 99.71 % |
| Readiness score | 98.66 of 100 |
| Status | Nacharbeit erforderlich (remediation required) |

The status shows why the score alone is not enough: 98.66 points, but 51 blocking findings. The match proves that rules and generator
agree on synthetic data. It says nothing about the hit rate on real data.

## Architecture

```mermaid
flowchart LR
    B[Browser] --> F[Next.js]
    F --> A[FastAPI]
    A --> P[(PostgreSQL)]
    A --> R[(Redis)]
    R --> W[Worker]
    W --> P
```

Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL 16, Redis with RQ, RapidFuzz, Next.js 16, React 19, TypeScript and
Tailwind CSS 4. Decisions and their consequences are described in [docs/architecture.md](docs/architecture.md).

Three decisions worth a look:

- **Broken references are data, not errors.** Master data tables have no foreign keys between each other, because missing targets are exactly
  what the application has to report.
- **A finding never changes its meaning.** It points to an immutable snapshot and to the rule version that produced it.
- **The model may explain, not decide.** It receives verified facts, has to cite them, and its answer is dropped if the format or a citation
  is wrong.

## Screens

| | |
| --- | --- |
| ![Findings](docs/screenshots/quality.png) | ![Migration readiness](docs/screenshots/readiness.png) |
| ![Duplicate comparison](docs/screenshots/duplicate.png) | ![Finding with evidence](docs/screenshots/issue.png) |

## Development

```bash
docker compose -f docker-compose.test.yml up -d --wait
```

```bash
cd backend && TEST_DATABASE_URL=postgresql+psycopg://guardian:guardian-test@localhost:55432/guardian_test uv run pytest
```

```bash
cd frontend && npm ci && npm run lint && npm run typecheck && npm run build
```

The browser tests need the running stack, a Playwright browser (`npx playwright install chromium`) and the demo password:

```bash
cd frontend && E2E_PASSWORD=your-demo-password npm run test:e2e
```

What was run, when and with which result is recorded in [docs/implementation-status.md](docs/implementation-status.md). All checks are listed in
[AGENTS.md](AGENTS.md).

## Optional language model

The assistant works without any model. To use one:

| Provider | Setting | Data leaves the machine |
| --- | --- | --- |
| Templates (default) | `AI_PROVIDER=offline` | no |
| Ollama in Compose | `AI_PROVIDER=ollama`, start with `docker compose --profile ollama up -d`, then pull the model | no |
| OpenAI | `AI_PROVIDER=openai`, `AI_ALLOW_EXTERNAL=true`, `OPENAI_API_KEY`, `OPENAI_MODEL` | yes, with placeholders instead of business keys |

## Documentation

| For | Documents |
| --- | --- |
| Consultants and business (German) | [Lastenheft](docs/german/Lastenheft.md), [Pflichtenheft](docs/german/Pflichtenheft.md), [Ist-Analyse](docs/german/Ist-Analyse.md), [Soll-Konzept](docs/german/Soll-Konzept.md), [Testkonzept](docs/german/Testkonzept.md), [Benutzerhandbuch](docs/german/Benutzerhandbuch.md) |
| SAP topics | [Domain model with sources](docs/sap-domain-model.md), [SAP integration](docs/sap-integration.md), [Migration readiness](docs/migration-readiness.md) |
| Technology | [Architecture](docs/architecture.md), [Rules](docs/data-quality-rules.md), [Security](docs/security.md), [Privacy](docs/privacy.md) |
| State | [Implementation status](docs/implementation-status.md), [Roadmap](docs/roadmap.md) |

## Limits

- The S/4HANA adapter was tested with scripted responses only.
- Rules, severities, required fields and weights are proposals of this project.
- The model of IS-U is simplified: one partner per account, no time slices, no partner roles.
- No statement of GDPR compliance is made. See [docs/privacy.md](docs/privacy.md) before using real data.

SAP, SAP S/4HANA and other SAP product names are trademarks of SAP SE. They are used here only to describe the subject.

## Licence

[MIT](LICENSE)
