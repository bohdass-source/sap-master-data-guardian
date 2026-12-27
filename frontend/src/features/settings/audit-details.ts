import {
  DUPLICATE_STATUS_LABELS,
  ENTITY_LABELS_SINGULAR,
  IMPORT_SOURCE_LABELS,
  ISSUE_STATUS_LABELS,
  REPORT_FORMAT_LABELS,
  REPORT_TYPE_LABELS,
  ROLE_LABELS,
  SEVERITY_LABELS,
  statusText,
} from "@/lib/labels";
import { ENTITY_TYPES, type EntityType, type JsonValue, type TimelineEntry } from "@/types/api";

const CHANGED: Record<string, string> = {
  display_name: "Name",
  role: "Rolle",
  is_active: "Kontostatus",
  password: "Passwort",
  enabled: "Aktivierung",
  severity: "Schweregrad",
  configuration: "Konfiguration",
  name_de: "Name",
  description_de: "Beschreibung",
};

const LOGIN_FAILURES: Record<string, string> = {
  unknown_user: "Unbekannter Benutzername",
  wrong_password: "Falsches Passwort",
  locked: "Konto vorübergehend gesperrt",
  inactive: "Konto deaktiviert",
};

type Formatter = (value: JsonValue, entry: TimelineEntry) => string | null;

const text = (label: string, labels?: Record<string, string>): Formatter => (value) =>
  value === null || value === "" ? null : `${label}: ${labels?.[String(value)] ?? String(value)}`;

/** Counts are only worth a line when something happened. */
const count = (label: string): Formatter => (value) => (value ? `${label}: ${String(value)}` : null);

const yes = (sentence: string): Formatter => (value) => (value === true ? sentence : null);

const people = (label: string): Formatter => (value, entry) => {
  const ids = Array.isArray(value) ? value : [value];
  const names = ids.flatMap((id) => (id === null ? [] : [entry.people[String(id)] ?? "Unbekannte Person"]));
  return names.length > 0 ? `${label}: ${names.join(", ")}` : null;
};

const status: Formatter = (value, entry) => {
  const labels: Record<string, string> = entry.object_type === "duplicate" ? DUPLICATE_STATUS_LABELS : ISSUE_STATUS_LABELS;
  return `${statusText(labels, String(entry.details.from_status))} → ${statusText(labels, String(value))}`;
};

/** Unlisted details, for example technical ids, are not shown. The order here is the order on screen. */
const FORMATTERS: Record<string, Formatter> = {
  changed: (value) =>
    Array.isArray(value) ? `Geändert: ${value.map((item) => CHANGED[String(item)] ?? String(item)).join(", ")}` : null,
  to_status: status,
  role: text("Rolle", ROLE_LABELS),
  is_active: (value) => `Konto: ${value === true ? "aktiv" : "deaktiviert"}`,
  enabled: (value) => `Regel: ${value === true ? "aktiv" : "inaktiv"}`,
  severity: text("Schweregrad", SEVERITY_LABELS),
  rule_version: text("Regelversion"),
  added: people("Zugriff erteilt"),
  removed: people("Zugriff entzogen"),
  assignments_removed: count("Aufgehobene Zuweisungen"),
  assigned_to: (value, entry) =>
    value === null ? "Niemandem zugewiesen" : people("Zugewiesen an")(value, entry),
  withdrawn_approvals: count("Zurückgenommene Freigaben"),
  source: text("Quelle", IMPORT_SOURCE_LABELS),
  version: text("Neue Version"),
  parent_version: text("Aus Version"),
  snapshot_version: text("Version"),
  as_of_date: (value) => (typeof value === "string" ? `Stichtag: ${value.split("-").reverse().join(".")}` : null),
  proposals: count("Übernommene Vorschläge"),
  records: count("Datensätze"),
  files: count("Dateien"),
  rows: count("Zeilen"),
  rejected: count("Abgelehnte Zeilen"),
  issues: count("Befunde"),
  blocking_issues: count("Blockierend"),
  report_type: text("Bericht", REPORT_TYPE_LABELS),
  report_format: text("Format", REPORT_FORMAT_LABELS),
  include_pii: yes("Mit personenbezogenen Daten im Klartext"),
  account_locked: yes("Konto danach gesperrt"),
  will_retry: yes("Wird wiederholt"),
};

function isEntityType(value: JsonValue | undefined): value is EntityType {
  return ENTITY_TYPES.some((type) => type === value);
}

/** What an event changed, in German. The API stores names of fields and states, never master data values. */
export function describeEvent(
  entry: TimelineEntry,
  fieldLabel: (entityType: EntityType, field: string) => string,
): string[] {
  const { details } = entry;
  const lines = Object.entries(FORMATTERS).flatMap(([key, format]) => {
    const value = details[key];
    return value === undefined ? [] : (format(value, entry) ?? []);
  });
  if (entry.action === "auth.login_failed") {
    lines.unshift(LOGIN_FAILURES[String(details.reason)] ?? "Unbekannter Grund");
  }
  if (isEntityType(details.entity_type)) {
    const record = ENTITY_LABELS_SINGULAR[details.entity_type];
    lines.unshift(details.entity_id ? `${record} ${String(details.entity_id)}` : `Objekttyp: ${record}`);
    if (typeof details.field === "string") lines.push(`Feld: ${fieldLabel(details.entity_type, details.field)}`);
  }
  return lines;
}
