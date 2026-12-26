"""German labels for enum values in generated documents."""

from app.domain.enums import (
    DuplicateStatus,
    IssueStatus,
    MappingStatus,
    ReadinessStatus,
    RuleCategory,
    Severity,
)

SEVERITY_DE: dict[Severity, str] = {
    Severity.CRITICAL: "Kritisch",
    Severity.HIGH: "Hoch",
    Severity.MEDIUM: "Mittel",
    Severity.LOW: "Niedrig",
}
CATEGORY_DE: dict[RuleCategory, str] = {
    RuleCategory.COMPLETENESS: "Vollständigkeit",
    RuleCategory.UNIQUENESS: "Eindeutigkeit",
    RuleCategory.VALIDITY: "Gültigkeit",
    RuleCategory.CONSISTENCY: "Konsistenz",
    RuleCategory.REFERENTIAL_INTEGRITY: "Referenzielle Integrität",
    RuleCategory.TIMELINESS: "Aktualität",
    RuleCategory.MIGRATION_READINESS: "Migrationsbereitschaft",
}
ISSUE_STATUS_DE: dict[IssueStatus, str] = {
    IssueStatus.OPEN: "Offen",
    IssueStatus.IN_REVIEW: "In Prüfung",
    IssueStatus.APPROVED: "Zur Korrektur freigegeben",
    IssueStatus.RESOLVED: "Gelöst",
    IssueStatus.REJECTED: "Korrektur abgelehnt",
    IssueStatus.FALSE_POSITIVE: "Kein Fehler",
    IssueStatus.WAIVED: "Akzeptiert",
}
DUPLICATE_STATUS_DE: dict[DuplicateStatus, str] = {
    DuplicateStatus.NEW: "Neu",
    DuplicateStatus.IN_REVIEW: "In Prüfung",
    DuplicateStatus.CONFIRMED: "Dublette bestätigt",
    DuplicateStatus.NOT_DUPLICATE: "Keine Dublette",
    DuplicateStatus.RESOLVED: "Erledigt",
}
READINESS_DE: dict[ReadinessStatus, str] = {
    ReadinessStatus.NOT_ASSESSED: "Nicht bewertet",
    ReadinessStatus.IN_PROGRESS: "Prüfung läuft",
    ReadinessStatus.REQUIRES_REMEDIATION: "Nacharbeit erforderlich",
    ReadinessStatus.READY_FOR_TECHNICAL_REVIEW: "Bereit für technische Prüfung",
}
MAPPING_STATUS_DE: dict[MappingStatus, str] = {
    MappingStatus.UNMAPPED: "Nicht zugeordnet",
    MappingStatus.MAPPED: "Zugeordnet",
    MappingStatus.VALIDATED: "Validiert",
    MappingStatus.REQUIRES_REVIEW: "Prüfung durch SAP-Beratung nötig",
}

# Evidence of a finding. The same texts are used in frontend/src/features/issues/evidence.tsx.
EVIDENCE_KEY_DE: dict[str, str] = {
    "reference": "Gesuchter Verweis",
    "reason": "Ursache",
    "length": "Anzahl Zeichen",
    "digits_only": "Enthält nur Ziffern",
    "leading_zero": "Beginnt mit 0",
    "other_record": "Anderer Datensatz",
    "other_records": "Andere Datensätze",
    "group_size": "Anzahl gleicher Datensätze",
    "scope": "Vergleich innerhalb",
    "score": "Ähnlichkeit in Prozent (keine Wahrscheinlichkeit)",
    "method": "Verfahren",
    "matching_fields": "Übereinstimmende Felder",
    "similarities": "Ähnlichkeit je Feld",
    "expected": "Erwartete abhängige Objekte",
    "installation": "Anlage",
    "overlap_from": "Überschneidung ab",
    "overlap_to": "Überschneidung bis",
    "further_overlaps_not_listed": "Weitere, nicht aufgeführte Überschneidungen",
    "connection_object_of_location": "Anschlussobjekt des Geräteplatzes",
    "connection_object_of_installation": "Anschlussobjekt der Anlage",
    "parent_entity": "Art des übergeordneten Objekts",
    "parent": "Übergeordnetes Objekt",
    "parent_division": "Sparte des übergeordneten Objekts",
    "parent_valid_from": "Übergeordnetes Objekt gültig ab",
    "parent_valid_to": "Übergeordnetes Objekt gültig bis",
    "left_entity": "Art des ersten Objekts",
    "left": "Erstes Objekt",
    "left_division": "Sparte des ersten Objekts",
    "right_entity": "Art des zweiten Objekts",
    "right": "Zweites Objekt",
    "right_division": "Sparte des zweiten Objekts",
    "changed_on": "Letzte Änderung",
    "age_days": "Alter in Tagen",
    "max_age_days": "Höchstalter in Tagen",
}
EVIDENCE_VALUE_DE: dict[str, str] = {
    "blank": "Feld ist leer",
    "not_found": "Verweis wurde nicht gefunden",
    "no_assignment": "Zuordnung fehlt",
    "placeholder": "Platzhalter statt eines echten Wertes",
    "format": "Falsches Format",
    "check_digit": "Falsche Prüfziffer",
    "reversed": "Ende liegt vor dem Beginn",
    "outside_parent": "Außerhalb der Gültigkeit des übergeordneten Objekts",
    "isolated": "Ohne abhängige Objekte",
    "outdated": "Datensatz ist veraltet",
    "dataset": "des gesamten Datenbestands",
    "division": "der gleichen Sparte",
    "exact": "Exakt",
    "normalized": "Normalisiert",
    "fuzzy": "Unscharf",
    "semantic": "Semantisch",
}
