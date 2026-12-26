# Implementation status

Version 0.1.0, state of 26 December 2026. Results are listed only when the check was really run. Environment: macOS (arm64), Docker.

## Checks that were run

| Check | Result |
| --- | --- |
| Backend tests with PostgreSQL 16 (`pytest --cov=app`) | 1012 passed, coverage 97 % |
| Ruff lint and format, mypy | no findings, 132 source files typed |
| Models against migration (`alembic check`) | no difference |
| Demo data and rule documentation up to date (`--check`) | yes |
| `scripts/seed_demo.py` against the Docker stack | 264 of 264 findings, 17 of 17 duplicate pairs, nothing additional |
| Generator and rules with 62 different seeds | nothing missing, nothing additional |
| ESLint, TypeScript, production build of the frontend | no errors |
| Playwright against the Docker stack, desktop and smartphone, with axe | 12 passed |
| GitHub Actions on Ubuntu, first run on 26 December 2026 | all four jobs passed: 1012 backend tests, 12 browser tests with the Chromium bundled with Playwright, dependency audit, secret scan of the history |
| Start in production mode in a separate Compose project | starts; API docs off; refuses the placeholder key and demo users |
| `pip-audit`, `npm audit` | no known vulnerabilities on that day |
| gitleaks on the working directory | only files that Git ignores: the local `.env` and the build output of Next.js |
| Assistant with a local Ollama model (`qwen3.5:4b`) | 3 explanations and 1 summary, 14 to 22 seconds each |

The local browser tests used an installed Chromium build (1243) that differs from the build bundled with Playwright 1.66.

## Not run

| Topic | State |
| --- | --- |
| Real SAP system | none was available; the S/4HANA adapter was tested with scripted HTTP responses |
| OpenAI provider | tested with scripted responses only |
| Semantic matching | code path tested without a real model; off by default |
| Load test, penetration test, screen reader, Firefox, Safari | not done |

## Implemented

| Module | State |
| --- | --- |
| Import: CSV, XLSX, JSON, mapping, preview, error file, atomic commit | done |
| Rules DQ-001 to DQ-021 with versioned configuration | done |
| Duplicate detection with reasons and review | done |
| Migration profiles, score, blocking reasons | done |
| Issue workflow, comments, assignment, four-eyes correction, new version | done |
| Assistant: offline templates, Ollama, OpenAI | done, see "Not run" |
| Reports and exports | done; HTML is not available for data exports, PDF is not offered |
| Roles, sessions, CSRF protection, masking, audit log | done |
| Queue, worker, recovery of interrupted runs | done |

## Review

The code was reviewed for correctness, security and user interface. The review reported 34 findings: 8 in the backend, 8 in security and 18
in the frontend. All were addressed, two of them by a clearer label or text only. Most serious was a way to unmask staged personal data by
changing the column mapping. The code changes in the backend have regression tests. In the frontend only the redirect, the search history
and the change of the data set have one; eight other fixes were checked once in the browser, the rest by reading, types and lint.

## Known limitations

- Files are parsed during the request; a workbook with 50,000 rows takes about 5 seconds.
- If a worker is killed hard, its run stays "running" for up to 17 minutes before it is taken over (three attempts at most).
- Discarding the first import of a new data set leaves an empty data set.
- The number of rejected rows includes rows of ignored sheets.
- The data set list and the record browser show score and status as of the assessment. Dashboard and readiness page include decisions.
- Rule settings are edited as JSON with English keys.
- Date fields use the format of the browser language.
- The user interface says "Datenbestand" and "Version"; some server messages say "Datensatz" and "Datenversion".
- Further security gaps: [security.md](security.md). Planned topics: [roadmap.md](roadmap.md).
