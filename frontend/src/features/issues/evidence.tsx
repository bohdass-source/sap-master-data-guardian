"use client";

import { DetailList } from "@/components/ui/panel";
import { useFieldLabel } from "@/features/datasets/queries";
import { formatDate, formatNumber, formatScore } from "@/lib/format";
import { ENTITY_LABELS_SINGULAR, MATCH_METHOD_LABELS } from "@/lib/labels";
import type { EntityType, JsonObject, JsonValue } from "@/types/api";

const KEY_LABELS: Record<string, string> = {
  reference: "Gesuchter Verweis",
  reason: "Ursache",
  length: "Anzahl Zeichen",
  digits_only: "Enthält nur Ziffern",
  leading_zero: "Beginnt mit 0",
  other_record: "Anderer Datensatz",
  other_records: "Andere Datensätze",
  group_size: "Anzahl gleicher Datensätze",
  scope: "Vergleich innerhalb",
  score: "Ähnlichkeit",
  method: "Verfahren",
  matching_fields: "Übereinstimmende Felder",
  similarities: "Ähnlichkeit je Feld",
  expected: "Erwartete abhängige Objekte",
  installation: "Anlage",
  overlap_from: "Überschneidung ab",
  overlap_to: "Überschneidung bis",
  further_overlaps_not_listed: "Weitere, nicht aufgeführte Überschneidungen",
  connection_object_of_location: "Anschlussobjekt des Geräteplatzes",
  connection_object_of_installation: "Anschlussobjekt der Anlage",
  parent_entity: "Art des übergeordneten Objekts",
  parent: "Übergeordnetes Objekt",
  parent_division: "Sparte des übergeordneten Objekts",
  parent_valid_from: "Übergeordnetes Objekt gültig ab",
  parent_valid_to: "Übergeordnetes Objekt gültig bis",
  left_entity: "Art des ersten Objekts",
  left: "Erstes Objekt",
  left_division: "Sparte des ersten Objekts",
  right_entity: "Art des zweiten Objekts",
  right: "Zweites Objekt",
  right_division: "Sparte des zweiten Objekts",
  changed_on: "Letzte Änderung",
  age_days: "Alter in Tagen",
  max_age_days: "Höchstalter in Tagen",
};

const VALUE_LABELS: Record<string, string> = {
  blank: "Feld ist leer",
  not_found: "Verweis wurde nicht gefunden",
  no_assignment: "Zuordnung fehlt",
  placeholder: "Platzhalter statt eines echten Wertes",
  format: "Falsches Format",
  check_digit: "Falsche Prüfziffer",
  reversed: "Ende liegt vor dem Beginn",
  outside_parent: "Außerhalb der Gültigkeit des übergeordneten Objekts",
  isolated: "Ohne abhängige Objekte",
  outdated: "Datensatz ist veraltet",
  dataset: "des gesamten Datenbestands",
  division: "der gleichen Sparte",
};

/** An open end is stored as an empty date. */
const OPEN_END_KEYS: readonly string[] = ["overlap_to", "valid_to", "parent_valid_to"];

const NAMES: Record<string, string> = { ...VALUE_LABELS, ...MATCH_METHOD_LABELS, ...ENTITY_LABELS_SINGULAR };

type FieldName = (field: string) => string;

/** Evidence is a small JSON object whose keys depend on the rule. */
export function Evidence({ entityType, evidence }: { entityType: EntityType; evidence: JsonObject }) {
  const fieldLabel = useFieldLabel();
  const entries = Object.entries(evidence);
  if (entries.length === 0) return <p className="text-ink-soft">Die Regel hat keine weiteren Angaben gespeichert.</p>;

  const fieldName: FieldName = (field) => {
    const label = fieldLabel(entityType, field);
    return label === field ? "Weitere Angabe" : label;
  };
  return (
    <DetailList
      columns={2}
      items={entries.map(([key, value]) => ({
        id: key,
        label: KEY_LABELS[key] ?? fieldName(key),
        value: <EvidenceValue name={key} value={value} fieldName={fieldName} />,
      }))}
    />
  );
}

interface EvidenceValueProps {
  name: string;
  value: JsonValue;
  fieldName: FieldName;
}

function EvidenceValue({ name, value, fieldName }: EvidenceValueProps) {
  if (value === null || value === "") return OPEN_END_KEYS.includes(name) ? "Unbefristet" : "Nicht vorhanden";
  if (typeof value === "boolean") return value ? "Ja" : "Nein";
  if (typeof value === "number") return name === "score" ? `${formatScore(value)} von 100` : formatNumber(value);
  if (typeof value === "string") {
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDate(value);
    return NAMES[value] ?? value;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return "Keine";
    const text = (item: string) => NAMES[item] ?? (name === "matching_fields" ? fieldName(item) : item);
    return value.map((item) => (typeof item === "string" ? text(item) : String(item))).join(", ");
  }
  return (
    <ul className="space-y-0.5">
      {Object.entries(value).map(([key, item]) => (
        <li key={key}>
          {KEY_LABELS[key] ?? fieldName(key)}:{" "}
          <EvidenceValue name={name === "similarities" ? "score" : key} value={item} fieldName={fieldName} />
        </li>
      ))}
    </ul>
  );
}
