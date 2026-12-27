# Architecture

A modular monolith: one Python code base that runs as API and as worker, a PostgreSQL database, a Redis queue and a Next.js frontend.

```mermaid
flowchart LR
    B[Browser] -->|same origin| F[Next.js frontend]
    F -->|proxy /api| A[FastAPI]
    A --> P[(PostgreSQL)]
    A -->|run id| R[(Redis)]
    R --> W[RQ worker]
    W --> P
    A -->|read only| M[Mock source or configured S/4HANA API]
    A -.->|optional| L[Ollama or OpenAI]
```

## Layers of the backend

| Layer | Path | Rule |
| --- | --- | --- |
| Domain | `app/domain` | field catalogue, enums, permissions, state machines; no I/O |
| Analysis | `app/quality`, `app/duplicate_detection`, `app/migration` | pure functions on a `DatasetView`, no database |
| Services | `app/services` | use cases, transactions, audit events |
| Repositories | `app/repositories` | object access and snapshots |
| API | `app/api` | thin routers, permission checks, schemas |
| Adapters | `app/integrations`, `app/ai` | external sources and text providers |

The field catalogue (`app/domain/catalog.py`) is the single description of 13 entities and 94 fields. Import mapping, validation, masking,
reports and the record browser use it.

## Flow of an assessment

1. An upload is parsed into staging rows (`source_records`). Every row keeps its raw values and its errors.
2. The commit creates one immutable snapshot in a single transaction. Groups that were not uploaded are taken from the previous snapshot.
3. `POST /assessments` stores a run with status `queued` and sends its id to Redis.
4. The worker loads the snapshot, runs the rules and the duplicate search, calculates metrics and readiness, and stores everything together.
5. Reviews and corrections refer to the stored findings. People can also propose a change of any record without a
   finding (`correction_proposals.issue_id` is empty). Approved proposals create a **new** snapshot, which is assessed again.

The run state lives in PostgreSQL. A recovery job puts runs back into the queue when Redis lost them or a worker died, at most three times.

## Decisions

| Decision | Reason | Consequence |
| --- | --- | --- |
| Snapshots are immutable, enforced by a trigger | an old result must stay explainable | corrections need a new version and more storage |
| Master data references have no foreign keys | broken references are what the application has to find | integrity is a rule result, not a database guarantee |
| Rules are code, configuration is versioned data | rules can be tested and reviewed | a new rule needs a release |
| A finding points to the rule version that produced it | later configuration changes must not alter history | more joins |
| Redis queue instead of a background task in the API process | runs survive a restart of the API | one more service |
| Synchronous SQLAlchemy with plain `def` endpoints | simpler transactions; load is moderate | throughput is limited by the thread pool |
| Generator does not import the rules engine | expected findings are an independent oracle | rule semantics are implemented twice on purpose |
| Unknown and forbidden objects both answer 404 | ids of other users must not be confirmed | less specific error messages |

## Database

34 tables: 13 for master data and 21 for operation. PostgreSQL triggers reject updates of master data and every change of `audit_events`
and `review_decisions`.

| Area | Tables |
| --- | --- |
| Identity | `users`, `user_sessions` |
| Data sets and import | `datasets`, `dataset_access`, `dataset_snapshots`, `import_jobs`, `import_files`, `source_records` |
| Quality | `quality_rules`, `rule_versions`, `assessment_runs`, `quality_issues`, `issue_comments`, `duplicate_candidates`, `correction_proposals`, `review_decisions` |
| Migration and output | `migration_profiles`, `mapping_profiles`, `reports`, `ai_generations`, `audit_events` |
| Master data | see [sap-domain-model.md](sap-domain-model.md) |

Timestamps are stored in UTC and shown in Europe/Berlin.

## Limits

- One worker process handles one assessment at a time. More workers can be started with `docker compose up --scale worker=2`; this was
  not load-tested.
- Files are parsed during the request. A workbook with 50,000 rows took about 5 seconds on the development machine.
- An assessment of 50,000 business partners and 50,000 contract accounts took about 2.5 seconds there. This is a single measurement, not a
  benchmark.
- Reports are stored in the database, which suits their size here but not very large exports.
