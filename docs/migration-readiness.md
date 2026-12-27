# Migration readiness

The readiness result answers one question: do the imported data meet the conditions of the chosen profile? It does not confirm that a target
system, release, customizing or migration object is suitable, and it does not guarantee a successful migration.

## Status

| Status | Shown as | Meaning |
| --- | --- | --- |
| `not_assessed` | Nicht bewertet | no completed assessment |
| `assessment_in_progress` | Prüfung läuft | first assessment is queued or running |
| `requires_remediation` | Nacharbeit erforderlich | at least one blocking reason |
| `ready_for_technical_review` | Bereit für technische Prüfung | no blocking reason; specialists can continue |

**The status does not follow from the score.** One open blocking finding is enough for `requires_remediation`, even at 99 points.

## Score

| Component | Default weight | Basis |
| --- | --- | --- |
| Completeness | 25 | filled required fields of the profile |
| Validity | 20 | records without a finding in this category |
| Referential integrity | 30 | records without a finding in this category |
| Uniqueness | 15 | records without a finding in this category; both records of a possible duplicate count |
| Consistency, timeliness, profile rules | 10 | records without a finding in this category |

```text
component = 100 * (1 - affected / checked)
score     = sum(weight * component) / sum(weight)      over components with a value
```

`checked` is the number of records of the object types that the enabled rules of the category examine. A record with several findings counts
once per component. The user interface shows weight, affected and checked records and the complete formula.

The weights are proposals of this project, not an SAP or industry standard.

## Blocking reasons

- an object type required by the profile is missing, or the snapshot is empty
- open findings that block according to the profile (by severity or by rule)
- a rule exceeds its limit in number or percent
- the share of records with reference violations is above the limit
- the score is below the minimum of the profile

## Effect of a review

| Decision | Score | Blocks |
| --- | --- | --- |
| False positive | ignored | no |
| Waived | still counts | no |
| Rejected, approved, resolved | still counts | yes, until a new assessment of the corrected version proves the change |

The page shows both values, *Bei Prüfung* and *Nach Review*, so that decisions never hide the original result.

## Built-in profiles

| Code | Purpose | Blocks | Minimum score |
| --- | --- | --- | --- |
| `data_quality_assessment` | first look, partial data allowed | critical findings | none |
| `selected_master_data_transfer` | transfer of selected master data | critical findings, DQ-012, DQ-013; more than 1 % reference violations | 95 |
| `transformation_preparation` | conversion of a complete stock | also DQ-006, DQ-007, DQ-015; more than 0.5 % reference violations | 97 |
| `custom_scope` | template for an own scope | critical findings | 90 |

All values are demonstration values. In a project they are agreed between the business department, the SAP team and the migration team.
Profiles can be copied and changed under *Migrationsbereitschaft → Migrationsprofil*.

## Using an export in a real migration

Exports carry the label "Prepared Data Quality Export — Not a Certified SAP Migration Template". To use the content, specialists have to:

1. choose the target object and the tool for their release (see [sap-integration.md](sap-integration.md));
2. compare every field of the mapping report with the target structure and set its status: `Unmapped`, `Mapped`, `Validated` or
   `Requires SAP Consultant Review`;
3. define value conversions, for example for account categories, divisions and payment terms, from the customizing of the target system;
4. decide on number ranges and on keeping old keys;
5. leave out personal data whose purpose has ended; SAP points out that migrating data that should have been deleted can be unlawful
   processing ([source 6](sap-integration.md#sources));
6. transform the file with the project's own tool and run a test load in a non-production system;
7. reconcile record counts and samples, and only then plan the productive load.

If the project uses the SAP S/4HANA migration cockpit with staging tables, SAP describes this order: create a project in a test system and
select migration objects, fill and prepare the staging tables, complete the mapping tasks, simulate (optional, writes nothing to the
target), migrate, correct errors with correction files
([The Migration Process](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/c67e14ff693e423aae2b96d9f3b0fc91.html),
[Simulating the Migration](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/0ee46d72aa734da6ba5d9285da4d7148.html)).
This application covers only the work before that: it finds and corrects defects in the source data. Its mapping status is a note for the
project and is not connected to the mapping tasks of the cockpit.

The built-in mapping is an example. No entry is marked as validated for a real system.
