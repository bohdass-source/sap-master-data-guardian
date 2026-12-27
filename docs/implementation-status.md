# Implementation status

Version 0.1.0, state of 27 December 2026. Results are listed only when the check was really run. Environment: macOS (arm64), Docker.

## Checks that were run

| Check | Result |
| --- | --- |
| Backend tests with PostgreSQL 16 (`pytest --cov=app`) | 1051 passed, coverage 97 % |
| Ruff lint and format, mypy | no findings, 132 source files typed |
| Models against migration (`alembic check`) | no difference |
| Demo data and rule documentation up to date (`--check`) | yes |
| `scripts/seed_demo.py` against the Docker stack | 265 of 265 findings, 17 of 17 duplicate pairs, nothing additional |
| Generator and rules with 62 different seeds | nothing missing, nothing additional |
| ESLint, TypeScript, production build of the frontend | no errors |
| Playwright against the Docker stack, desktop and smartphone, with axe | 15 passed |
| Live rights check: 58 API calls with real objects for each of the six roles, without login and without CSRF token | 433 requests, no deviation from the expected matrix |
| Automatic click-through of all pages for each of the six roles | 1780 clicks, no failed request, no console error; repeated table rows were sampled, buttons that finally delete, discard or apply were not part of it |
| GitHub Actions on Ubuntu, 27 December 2026, before the check against the reference documents | all four jobs passed: backend, frontend, browser tests with the Chromium bundled with Playwright, dependency audit and secret scan of the history. Later runs: [Actions](https://github.com/bohdass-source/sap-master-data-guardian/actions) |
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
| Change of any record without a finding, with approval by a second person | done; keys cannot be changed, new records need an import |
| Assistant: offline templates, Ollama, OpenAI | done, see "Not run" |
| Reports and exports | done; HTML is not available for data exports, PDF is not offered |
| Roles, sessions, CSRF protection, masking, audit log | done |
| Queue, worker, recovery of interrupted runs | done |

## Review

The code was reviewed for correctness, security and user interface. The review reported 34 findings: 8 in the backend, 8 in security and 18
in the frontend. All were addressed, two of them by a clearer label or text only. Most serious was a way to unmask staged personal data by
changing the column mapping. The code changes in the backend have regression tests. In the frontend only the redirect, the search history
and the change of the data set have one; eight other fixes were checked once in the browser, the rest by reading, types and lint.

### Role audit of 27 December 2026

Three independent passes over the running application (working roles, administration and audit, direct API calls) and a fourth one that
tried to refute them confirmed 29 findings, some of them reported twice. None allowed a call that the role matrix forbids. The most
important ones:

- A correction could point to a record that does not exist, and the finding was closed nevertheless.
- A finding could be closed while its proposal was still undecided.
- A name in the wrong column of a faulty import file was shown unmasked.
- An owner whose role was changed to auditor could still share the data set.
- The audit log page did not show what was changed.
- A link to a deleted data set silently opened another one.
- The demo data were shared with nobody, so steward and reviewer saw an empty application.

All were fixed. Two were solved by a clearer text only: switching a rule on or off is logged but not versioned, and free text cannot be
masked. The changes in the backend have regression tests; in the frontend the main ones have browser tests or were checked once in the browser.

### Check against the reference documents, 27 December 2026

The model, the MaLo-ID check, the notes on migration and the privacy page were compared with SAP's pages on S/4HANA Utilities, IS-U master
data and the migration cockpit, the MaLo-ID guide published by the Bundesnetzagentur and the text of the GDPR. The entities, their
references and the check digit agree with the sources. Three rules did not and were corrected (migrations `0003` and `0004`):

- DQ-013 ignored a MaLo-ID that was used again for another Marktlokation in a later period, although an ID is assigned only once.
- DQ-011 reported one device that is assigned to two installations, although SAP describes this for Marktlokation and Messlokation.
- DQ-019 reported devices in stock, although SAP creates a device before it is installed.

An independent second pass also corrected statements in the documentation, mainly on [privacy.md](privacy.md). The differences between model and sources that remain are listed under "Simplifications" in
[sap-domain-model.md](sap-domain-model.md).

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
