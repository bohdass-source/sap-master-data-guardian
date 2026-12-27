# Privacy

The repository contains only generated, fictional data. This page describes the technical measures and the open tasks of an operator.
**It is not legal advice and not a statement of GDPR compliance.** Whether a use is lawful depends on purpose, contract, system
environment and organisation.

## Personal data in the model

The catalogue marks personal fields with `pii=True`, mainly names and contact and address data of business partners and connection objects.
Business keys such as partner or contract numbers can also identify a person when combined with other systems. Article 4(1) GDPR names
identification numbers explicitly. **Masked data is therefore still personal data:** masking hides names, street, house number and contact
data, but keys, postal code and city stay visible for every role that can open the data set. The first character of a masked value also
stays visible, so that records can be told apart.

| Place | What is stored |
| --- | --- |
| Staging rows and snapshots | imported values, including personal data |
| Findings and evidence | keys, field names and technical facts such as validity dates; no values of personal fields |
| Duplicate candidates | keys, similarity and the compared values of both records, including names, address and contact data; masked on output without `pii:read` |
| Correction proposals | old and new value of one field |
| Comments | free text; users are asked not to enter personal data |
| Reports | personal fields masked by default; a role with the permission can include them |
| Audit log | who, what, when, object id; no master data values |
| Generated texts | not stored; only metadata such as provider, model, hash of the prompt, duration and user |

## Measures

- **Minimisation:** only catalogue fields are taken over. Unmapped columns stay in staging and disappear when it is deleted.
- **Masking:** the API masks personal fields for roles without `pii:read`, and by default for everyone in the record browser. Showing them
  is a separate request that is logged. A role without `pii:read` cannot use the mapping of an import to get
  around the masking; a role with it can, see the known gaps in [security.md](security.md).
- **Text generation:** offline templates are the default. An external provider needs `AI_PROVIDER=openai` **and** `AI_ALLOW_EXTERNAL=true`.
  Values of personal fields and free text of the record are never part of the request. Facts of the finding are, for example validity dates,
  division and date of the last change. Keys are replaced by placeholders, and a question is redacted for obvious personal data. Models with a cloud suffix in Ollama
  are treated as external.
- **Access:** data sets are visible to their owner, to users they are shared with, to administrators, to SAP
  consultants and to auditors.

## Retention and deletion

| Data | Period | How |
| --- | --- | --- |
| Discarded import | immediately | staging rows and column names are deleted with the discard; the file name stays until the data set is purged |
| Deleted data set | chosen by the operator | `python -m app.cli purge --older-than-days 30` shows what would go, `--yes` deletes it |
| Reports | `REPORT_RETENTION_DAYS`, default 90 | same command |
| Expired sessions | – | same command |
| Audit events and review decisions | not deleted | append-only and not removed by the command; audit events contain user id and display name, decisions user id and the reason as free text |

The command is not scheduled. The operator has to run it regularly, for example with cron.

Snapshots are immutable, so a single person cannot be removed from one. The data set has to be deleted and purged and, if needed, imported
again without that person. Database backups are outside the application.

## Relation to the GDPR

Checked against the text of [Regulation (EU) 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/). The table shows what the
application contributes and what stays open. It is not a compliance assessment.

| Article | Contribution | Open for the operator |
| --- | --- | --- |
| 5(1)(c) data minimisation | only catalogue fields are taken over, masking | decide which fields are needed at all |
| 5(1)(d), 16 accuracy, rectification | corrections with approval and history | correct the leading system; the old version keeps the old value |
| 5(1)(e), 17 storage limitation, erasure | purge command, retention period for reports | no erasure of one person inside a version, no deletion of audit events and review decisions |
| 15, 20 access, portability | records can be found by key, postal code or city and exported | the search does not cover names, street or contact data, so find the partner number in the leading system first |
| 25 protection by design and by default | masked in the record browser, finding details and reports, and always without `pii:read`; stewards, reviewers and employees see only own or shared data sets | administrators, SAP consultants and auditors see all data sets; duplicate comparison, import preview and proposals show clear values to roles with `pii:read` |
| 28 processors | no external service by default | contracts with hosting and model providers |
| 30 records of processing | audit log helps with the facts | the record itself |
| 32 security | see [security.md](security.md) | encryption of disks and backups, HTTPS, regular tests |
| 35 impact assessment | – | check whether one is needed |

## Tasks for an operator before using real data

1. Define purpose, legal basis and retention period, and record the processing activity.
2. Involve the data protection officer; check whether a data protection impact assessment is needed.
3. Agree on processing contracts with hosting and, if used, model providers.
4. Prefer pseudonymised extracts. Most rules need keys and dates, not names.
5. Decide on the retention of audit events, which refer to employees, and involve the works council where required.
6. Restrict roles and review shared data sets regularly.
