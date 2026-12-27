"""Collects report content from stored results. Nothing here calculates new quality figures."""

import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.clock import format_berlin, format_date
from app.domain.catalog import CATALOG
from app.domain.enums import EntityType, IssueStatus, MappingStatus
from app.domain.labels import (
    CATEGORY_DE,
    DUPLICATE_STATUS_DE,
    ISSUE_STATUS_DE,
    MAPPING_STATUS_DE,
    READINESS_DE,
    SEVERITY_DE,
)
from app.domain.masking import mask_record
from app.migration.readiness import IssueState
from app.models import (
    AssessmentRun,
    Dataset,
    DatasetSnapshot,
    DuplicateCandidate,
    MappingProfile,
    MigrationProfile,
    QualityIssue,
)
from app.repositories.snapshots import load_view
from app.schemas.assessments import ReadinessResult, RunMetrics
from app.schemas.reports import MappingEntry
from app.services.refs import user_refs
from app.services.tables import Table

DISCLAIMER_DE = (
    "Dieser Bericht bewertet die Qualität der importierten Daten nach konfigurierten Regeln. Er bestätigt "
    "nicht die technische Eignung eines Zielsystems, Releases, Customizings oder Migrationsobjekts."
)
OPEN_STATUSES = (IssueStatus.OPEN, IssueStatus.IN_REVIEW)


@dataclass(frozen=True, slots=True)
class Content:
    title: str
    lead: str
    info: list[tuple[str, Any]]
    tables: list[Table]


def _run_info(
    session: Session, dataset: Dataset, snapshot: DatasetSnapshot, run: AssessmentRun
) -> list[tuple[str, Any]]:
    return [
        ("Datensatz", dataset.name),
        ("Datenversion", f"Version {snapshot.version}"),
        ("Synthetische Daten", dataset.is_synthetic),
        ("Migrationsprofil", session.get_one(MigrationProfile, run.profile_id).name_de),
        ("Stichtag", format_date(run.as_of_date)),
        ("Prüfung abgeschlossen", format_berlin(run.finished_at) if run.finished_at else None),
    ]


def quality_report(
    session: Session,
    dataset: Dataset,
    snapshot: DatasetSnapshot,
    run: AssessmentRun,
    *,
    after_review: ReadinessResult,
    issues: Sequence[QualityIssue],
    states: Mapping[uuid.UUID, IssueState],
    duplicates: Sequence[DuplicateCandidate],
) -> Content:
    metrics = RunMetrics.model_validate(run.metrics)
    readiness = ReadinessResult.model_validate(run.readiness)
    info = [
        *_run_info(session, dataset, snapshot, run),
        ("Status bei Prüfung", READINESS_DE[readiness.status]),
        ("Status nach Review", READINESS_DE[after_review.status]),
        ("Readiness-Score bei Prüfung", run.score),
        ("Readiness-Score nach Review", after_review.score),
        ("Berechnung", readiness.formula_de),
        ("Datensätze gesamt", metrics.total_records),
        ("Gültige Datensätze (auch mit Dublettenverdacht)", metrics.valid_records),
        ("Fehlerhafte Datensätze (ohne Dublettenverdacht)", metrics.invalid_records),
        ("Befunde gesamt", metrics.issues_total),
        ("Blockierende Befunde", metrics.blocking_issues),
        ("Referenzverletzungen", metrics.reference_violations),
        ("Datensätze in Dublettenkandidaten", metrics.duplicate_candidates),
        ("Vollständigkeit in %", metrics.completeness_percent),
        ("Hinweis", DISCLAIMER_DE),
    ]
    issue_status = Counter(i.status for i in issues)
    pair_status = Counter(d.status for d in duplicates)
    tables = [
        Table(
            "Score",
            "Zusammensetzung des Scores (Gewichte der Anwendung, keine SAP-Methodik)",
            ["Kriterium", "Gewicht in %", "Wert", "Beitrag", "Betroffen", "Geprüft"],
            [
                [
                    c.label_de,
                    round(c.weight * 100, 1),
                    c.value,
                    round(c.contribution, 2),
                    c.affected,
                    c.checked,
                ]
                for c in readiness.components
            ],
        ),
        Table(
            "Gruende",
            "Gründe für die Einstufung bei der Prüfung",
            ["Wirkung", "Grund"],
            [["Blockierend" if r.blocking else "Hinweis", r.message_de] for r in readiness.reasons],
        ),
        Table(
            "Datenobjekte",
            "Ergebnis je Datenobjekt",
            [
                "Datenobjekt",
                "Gesamt",
                "Gültig",
                "Fehlerhaft",
                "In Dublettenkandidaten",
                "Referenzverletzungen",
                "Blockierend",
                "Hinweise",
                "Vollständigkeit in %",
            ],
            [
                [
                    CATALOG[m.entity_type].label_de_plural,
                    m.total_records,
                    m.valid_records,
                    m.invalid_records,
                    m.duplicate_candidates,
                    m.reference_violations,
                    m.blocking_issues,
                    m.warnings,
                    m.completeness_percent,
                ]
                for m in metrics.entities
            ],
        ),
        Table(
            "Regeln",
            "Ergebnis je Regel",
            [
                "Regel",
                "Bezeichnung",
                "Kategorie",
                "Schweregrad",
                "Geprüft",
                "Befunde",
                "Betroffene Datensätze",
            ],
            [
                [
                    r.rule_code,
                    r.name_de,
                    CATEGORY_DE[r.category],
                    SEVERITY_DE[r.severity],
                    r.checked_records,
                    r.findings,
                    r.affected_records,
                ]
                for r in metrics.rules
            ],
        ),
        Table(
            "Blockierend",
            "Offene blockierende Befunde",
            ["Regel", "Datenobjekt", "Datensatz", "Beschreibung", "Status"],
            [
                [
                    i.rule_code,
                    CATALOG[i.entity_type].label_de,
                    i.entity_id,
                    i.description,
                    ISSUE_STATUS_DE[i.status],
                ]
                for i in issues
                if i.blocking and states[i.id].enforced
            ],
        ),
        Table(
            "Review",
            "Stand der Bearbeitung",
            ["Gegenstand", "Status", "Anzahl"],
            [["Befunde", ISSUE_STATUS_DE[s], issue_status[s]] for s in ISSUE_STATUS_DE if issue_status[s]]
            + [
                ["Dublettenkandidaten", DUPLICATE_STATUS_DE[s], pair_status[s]]
                for s in DUPLICATE_STATUS_DE
                if pair_status[s]
            ],
        ),
    ]
    if metrics.notes:
        tables.append(
            Table("Hinweise_Lauf", "Hinweise zum Prüflauf", ["Hinweis"], [[n] for n in metrics.notes])
        )
    lead = (
        f"Datenqualitätsprüfung abgeschlossen: {metrics.issues_total} Befunde in {metrics.total_records} "
        f"Datensätzen, davon {metrics.blocking_issues} blockierend."
    )
    return Content("Datenqualitätsbericht", lead, info, tables)


def issues_report(
    session: Session,
    dataset: Dataset,
    snapshot: DatasetSnapshot,
    run: AssessmentRun,
    *,
    issues: Sequence[QualityIssue],
    only_open: bool,
) -> Content:
    selected = [i for i in issues if i.status in OPEN_STATUSES] if only_open else list(issues)
    people = user_refs(session, (i.assigned_to for i in selected))

    def field_label(issue: QualityIssue) -> str | None:
        return CATALOG[issue.entity_type].field(issue.field).label_de if issue.field else None

    rows = [
        [
            str(i.id),
            i.rule_code,
            SEVERITY_DE[i.severity],
            CATEGORY_DE[i.category],
            CATALOG[i.entity_type].label_de,
            i.entity_id,
            field_label(i),
            i.blocking,
            ISSUE_STATUS_DE[i.status],
            i.description,
            i.proposed_action,
            people[i.assigned_to].display_name if i.assigned_to in people else None,
        ]
        for i in selected
    ]
    headers = [
        "Befund-ID",
        "Regel",
        "Schweregrad",
        "Kategorie",
        "Datenobjekt",
        "Datensatz",
        "Feld",
        "Blockierend",
        "Status",
        "Beschreibung",
        "Vorgeschlagenes Vorgehen",
        "Zugewiesen an",
    ]
    info = [
        *_run_info(session, dataset, snapshot, run),
        ("Umfang", "Nur offene Befunde" if only_open else "Alle Befunde"),
    ]
    return Content(
        "Befundbericht", f"{len(rows)} Befunde", info, [Table("Befunde", "Befunde", headers, rows)]
    )


def mapping_report(profile: MappingProfile) -> Content:
    entries = [MappingEntry.model_validate(e) for e in profile.entries]
    counts = Counter(e.status for e in entries)
    rows = [
        [
            CATALOG[e.entity_type].label_de,
            e.source_field,
            CATALOG[e.entity_type].field(e.source_field).label_de,
            e.target_object,
            e.target_field,
            e.transformation,
            MAPPING_STATUS_DE[e.status],
            e.note,
        ]
        for e in entries
    ]
    info: list[tuple[str, Any]] = [
        ("Mapping-Profil", profile.name_de),
        ("Beschreibung", profile.description_de),
    ]
    info += [(MAPPING_STATUS_DE[s], counts[s]) for s in MappingStatus]
    headers = [
        "Datenobjekt",
        "Quellfeld",
        "Bezeichnung",
        "Zielobjekt",
        "Zielfeld",
        "Umsetzung",
        "Status",
        "Bemerkung",
    ]
    return Content(
        "Mapping-Bericht",
        f"{len(rows)} Feldzuordnungen",
        info,
        [Table("Mapping", "Zuordnungen", headers, rows)],
    )


def _headers(entity_type: EntityType, renames: Mapping[tuple[EntityType, str], str]) -> list[str]:
    """Target names from validated mapping entries; ambiguous names fall back to the source name."""
    names = CATALOG[entity_type].field_names
    headers = [renames.get((entity_type, n), n) for n in names]
    # A source name that is used again can collide with another target name, so repeat until stable.
    while True:
        taken = Counter([*headers, "Prüfstatus"])
        unique = [h if taken[h] == 1 else n for h, n in zip(headers, names, strict=True)]
        if unique == headers:
            return headers
        headers = unique


def data_export(
    session: Session,
    dataset: Dataset,
    snapshot: DatasetSnapshot,
    *,
    entity_types: Sequence[EntityType],
    include_pii: bool,
    run: AssessmentRun | None,
    states: Mapping[uuid.UUID, IssueState],
    mapping: MappingProfile | None,
) -> Content:
    view = load_view(session, snapshot.id)
    affected: dict[tuple[EntityType, str], bool] = {}
    for state in states.values():
        if state.counted:
            for record_id in state.records:
                blocks = state.blocking and state.enforced
                affected[record_id] = affected.get(record_id, False) or blocks

    def check_state(entity_type: EntityType, key: str) -> str:
        if run is None:
            return "Nicht geprüft"
        found = affected.get((entity_type, key))
        return "Ohne Befund" if found is None else "Blockierender Befund" if found else "Mit Befund"

    renames: dict[tuple[EntityType, str], str] = {}
    if mapping:
        for raw in mapping.entries:
            entry = MappingEntry.model_validate(raw)
            if entry.status is MappingStatus.VALIDATED:
                renames[entry.entity_type, entry.source_field] = entry.target_field

    tables = []
    for entity_type in entity_types:
        definition = CATALOG[entity_type]
        body = []
        for record in view.all(entity_type):
            shown = record if include_pii else mask_record(entity_type, record)
            body.append(
                [
                    *(shown[n] for n in definition.field_names),
                    check_state(entity_type, record[definition.key]),
                ]
            )
        tables.append(
            Table(
                entity_type.value,
                definition.label_de_plural,
                [*_headers(entity_type, renames), "Prüfstatus"],
                body,
            )
        )
    info: list[tuple[str, Any]] = [
        ("Datensatz", dataset.name),
        ("Datenversion", f"Version {snapshot.version}"),
        ("Synthetische Daten", dataset.is_synthetic),
        ("Personenbezogene Daten", "im Klartext" if include_pii else "maskiert"),
        (
            "Prüfstatus aus Prüfung",
            format_berlin(run.finished_at) if run and run.finished_at else "Keine Prüfung",
        ),
        ("Mapping-Profil", mapping.name_de if mapping else "Keines"),
        ("Hinweis", "Keine Vorlage für SAP Migration Cockpit. Zielstruktur im Projekt festlegen und prüfen."),
    ]
    return Content("Datenexport", f"{sum(len(t.rows) for t in tables)} Datensätze", info, tables)
