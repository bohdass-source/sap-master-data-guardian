# Privacy

The repository contains only generated, fictional data. This page describes the technical measures and the open tasks of an operator.
**It is not legal advice and not a statement of GDPR compliance.** Whether a use is lawful depends on purpose, contract, system
environment and organisation.

## Personal data in the model

The catalogue marks personal fields with `pii=True`, mainly names and contact and address data of business partners and connection objects.
Business keys such as partner or contract numbers can also identify a person when combined with other systems.

| Place | What is stored |
| --- | --- |
| Staging rows and snapshots | imported values, including personal data |
| Findings and evidence | keys, field names and technical facts; no values of personal fields |
| Correction proposals | old and new value of one field |
| Comments | free text; users are asked not to enter personal data |
| Reports | personal fields masked by default; a role with the permission can include them |
| Audit log | who, what, when, object id; no master data values |
| Generated texts | stored with facts and metadata; a question is redacted for obvious personal data |

## Measures

- **Minimisation:** only catalogue fields are taken over. Unmapped columns stay in staging and disappear when it is deleted.
- **Masking:** the API masks personal fields for roles without `pii:read`, and by default for everyone in the record browser. Showing them
  is a separate request that is logged. The mapping of an import cannot be used to get around the masking.
- **Text generation:** offline templates are the default. An external provider needs `AI_PROVIDER=openai` **and** `AI_ALLOW_EXTERNAL=true`.
  Values of the affected record are never part of the request, and keys are replaced by placeholders. Models with a cloud suffix in Ollama
  are treated as external.
- **Access:** data sets are visible to their owner, to users they are shared with, to administrators, to SAP
  consultants and to auditors.

## Retention and deletion

| Data | Period | How |
| --- | --- | --- |
| Discarded import | immediately | staging rows are deleted with the discard |
| Deleted data set | chosen by the operator | `python -m app.cli purge --older-than-days 30` shows what would go, `--yes` deletes it |
| Reports | `REPORT_RETENTION_DAYS`, default 90 | same command |
| Expired sessions | – | same command |
| Audit events and review decisions | not deleted | append-only; they contain user ids |

The command is not scheduled. The operator has to run it regularly, for example with cron.

Snapshots are immutable, so a single person cannot be removed from one. The data set has to be deleted and purged and, if needed, imported
again without that person. Database backups are outside the application.

## Tasks for an operator before using real data

1. Define purpose, legal basis and retention period, and record the processing activity.
2. Involve the data protection officer; check whether a data protection impact assessment is needed.
3. Agree on processing contracts with hosting and, if used, model providers.
4. Prefer pseudonymised extracts. Most rules need keys and dates, not names.
5. Decide on the retention of audit events, which refer to employees, and involve the works council where required.
6. Restrict roles and review shared data sets regularly.
