import type {
  DuplicateStatus,
  EntityType,
  ImportSource,
  ImportStatus,
  IssueStatus,
  MappingStatus,
  MatchMethod,
  ProposalStatus,
  ReadinessStatus,
  ReportFormat,
  ReportType,
  Role,
  RuleCategory,
  RunStatus,
  ScoreWeights,
  Severity,
  SnapshotKind,
} from "@/types/api";

export const ENTITY_LABELS: Record<EntityType, string> = {
  business_partners: "Geschäftspartner",
  contract_accounts: "Vertragskonten",
  connection_objects: "Anschlussobjekte",
  premises: "Verbrauchsstellen",
  installations: "Anlagen",
  contracts: "Verträge",
  device_locations: "Geräteplätze",
  devices: "Geräte / Zähler",
  points_of_delivery: "Zählpunkte (PoD)",
  market_locations: "Marktlokationen",
  metering_locations: "Messlokationen",
  location_assignments: "MaLo/MeLo-Zuordnungen",
  pod_assignments: "Zählpunkt/Markt-Zuordnungen",
};

export const ENTITY_LABELS_SINGULAR: Record<EntityType, string> = {
  business_partners: "Geschäftspartner",
  contract_accounts: "Vertragskonto",
  connection_objects: "Anschlussobjekt",
  premises: "Verbrauchsstelle",
  installations: "Anlage",
  contracts: "Vertrag",
  device_locations: "Geräteplatz",
  devices: "Gerät / Zähler",
  points_of_delivery: "Zählpunkt (PoD)",
  market_locations: "Marktlokation",
  metering_locations: "Messlokation",
  location_assignments: "MaLo/MeLo-Zuordnung",
  pod_assignments: "Zählpunkt/Markt-Zuordnung",
};

export const SEVERITY_LABELS: Record<Severity, string> = {
  critical: "Kritisch",
  high: "Hoch",
  medium: "Mittel",
  low: "Niedrig",
};

export const CATEGORY_LABELS: Record<RuleCategory, string> = {
  completeness: "Vollständigkeit",
  uniqueness: "Eindeutigkeit",
  validity: "Gültigkeit",
  consistency: "Konsistenz",
  referential_integrity: "Referenzielle Integrität",
  timeliness: "Aktualität",
  migration_readiness: "Migrationsbereitschaft",
};

export const ISSUE_STATUS_LABELS: Record<IssueStatus, string> = {
  open: "Offen",
  in_review: "In Prüfung",
  approved: "Zur Korrektur freigegeben",
  resolved: "Gelöst",
  rejected: "Korrektur abgelehnt",
  false_positive: "Kein Fehler",
  waived: "Akzeptiert",
};

/** Button texts for transitions; the API decides which ones are offered. */
export const ISSUE_TRANSITION_LABELS: Record<IssueStatus, string> = {
  open: "Wieder öffnen",
  in_review: "In Prüfung nehmen",
  approved: "Zur Korrektur freigeben",
  resolved: "Als gelöst markieren",
  rejected: "Korrektur ablehnen",
  false_positive: "Als kein Fehler einstufen",
  waived: "Abweichung akzeptieren",
};

export const DUPLICATE_STATUS_LABELS: Record<DuplicateStatus, string> = {
  new: "Neu",
  in_review: "In Prüfung",
  confirmed_duplicate: "Dublette bestätigt",
  not_duplicate: "Keine Dublette",
  resolved: "Erledigt",
};

export const DUPLICATE_TRANSITION_LABELS: Record<DuplicateStatus, string> = {
  new: "Zurücksetzen",
  in_review: "In Prüfung nehmen",
  confirmed_duplicate: "Als Dublette bestätigen",
  not_duplicate: "Als keine Dublette einstufen",
  resolved: "Als erledigt markieren",
};

export const MATCH_METHOD_LABELS: Record<MatchMethod, string> = {
  exact: "Exakt",
  normalized: "Normalisiert",
  fuzzy: "Unscharf",
  semantic: "Semantisch",
};

export const PROPOSAL_STATUS_LABELS: Record<ProposalStatus, string> = {
  proposed: "Vorgeschlagen",
  approved: "Freigegeben",
  rejected: "Abgelehnt",
  applied: "Angewendet",
};

export const RUN_STATUS_LABELS: Record<RunStatus, string> = {
  queued: "In Warteschlange",
  running: "Läuft",
  completed: "Abgeschlossen",
  failed: "Fehlgeschlagen",
};

export const READINESS_STATUS_LABELS: Record<ReadinessStatus, string> = {
  not_assessed: "Nicht bewertet",
  assessment_in_progress: "Prüfung läuft",
  requires_remediation: "Nacharbeit erforderlich",
  ready_for_technical_review: "Bereit für technische Prüfung",
};

export const IMPORT_STATUS_LABELS: Record<ImportStatus, string> = {
  staged: "Wartet auf Freigabe",
  invalid: "Dateifehler",
  committed: "Übernommen",
  discarded: "Verworfen",
};

export const IMPORT_SOURCE_LABELS: Record<ImportSource, string> = {
  upload: "Dateiupload",
  synthetic: "Synthetische Daten",
  mock_sap: "Mock-SAP",
  s4hana: "S/4HANA-Adapter",
};

export const SNAPSHOT_KIND_LABELS: Record<SnapshotKind, string> = {
  import: "Import",
  corrected: "Bereinigt",
};

export const MAPPING_STATUS_LABELS: Record<MappingStatus, string> = {
  unmapped: "Nicht zugeordnet",
  mapped: "Zugeordnet",
  validated: "Validiert",
  requires_sap_consultant_review: "Prüfung durch SAP-Beratung nötig",
};

export const REPORT_TYPE_LABELS: Record<ReportType, string> = {
  data_quality_report: "Datenqualitätsbericht",
  issues_report: "Befundliste",
  mapping_report: "Mapping-Bericht",
  data_export: "Datenexport",
};

export const REPORT_FORMAT_LABELS: Record<ReportFormat, string> = {
  csv: "CSV",
  xlsx: "Excel (XLSX)",
  json: "JSON",
  html: "HTML",
};

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Administration",
  sap_consultant: "SAP-Beratung",
  data_steward: "Data Steward",
  reviewer: "Fachprüfung",
  auditor: "Revision",
  employee: "Mitarbeiter (Lesezugriff)",
};

export const WEIGHT_LABELS: Record<keyof ScoreWeights, string> = {
  completeness: "Vollständigkeit",
  validity: "Gültigkeit",
  referential_integrity: "Referenzielle Integrität",
  uniqueness: "Eindeutigkeit",
  other: "Konsistenz, Aktualität und Profilvorgaben",
};

export const OBJECT_TYPE_LABELS: Record<string, string> = {
  user: "Benutzer",
  dataset: "Datenbestand",
  snapshot: "Version",
  import: "Import",
  assessment: "Prüfung",
  issue: "Befund",
  proposal: "Korrekturvorschlag",
  duplicate: "Dublettenkandidat",
  rule: "Regel",
  profile: "Migrationsprofil",
  mapping_profile: "Mapping-Profil",
  report: "Bericht",
  ai_generation: "Erläuterung",
};

/** Decision histories carry plain strings; unknown values are shown neutrally instead of raw. */
export function statusText(labels: Record<string, string>, value: string): string {
  return labels[value] ?? "Unbekannter Status";
}
