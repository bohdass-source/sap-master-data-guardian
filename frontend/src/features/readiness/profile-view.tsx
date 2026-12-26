"use client";

import { useState } from "react";
import { Badge, SeverityBadge } from "@/components/ui/badge";
import { DetailList, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { DataTable, Td, Th } from "@/components/ui/table";
import { useProfiles } from "@/features/assessments/queries";
import { useFieldLabel } from "@/features/datasets/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { useRules } from "@/features/issues/queries";
import { formatCount, formatNumber, formatPercent, formatScore } from "@/lib/format";
import { ENTITY_LABELS, WEIGHT_LABELS } from "@/lib/labels";
import { ENTITY_TYPES, type ProfileConfig, type ProfileOut, type ScoreWeights } from "@/types/api";

const WEIGHT_KEYS = Object.keys(WEIGHT_LABELS) as (keyof ScoreWeights)[];

export function ProfileView({ profileId }: { profileId: string | null }) {
  const profiles = useProfiles();
  const [selected, setSelected] = useState(profileId ?? "");
  return (
    <QueryView query={profiles} rows={6}>
      {(items) => {
        const profile = items.find((item) => item.id === selected) ?? items[0];
        if (!profile) return <p className="text-ink-soft">Es ist kein Migrationsprofil angelegt.</p>;
        return (
          <div className="space-y-6">
            <div className="max-w-lg">
              <FilterSelect
                label="Migrationsprofil"
                value={profile.id}
                onChange={setSelected}
                options={items.map((item) => [
                  item.id,
                  item.id === profileId ? `${item.name_de} (in dieser Prüfung verwendet)` : item.name_de,
                ])}
              />
            </div>
            <p className="text-ink-soft">
              Angezeigt werden die aktuellen Vorgaben. Abgeschlossene Prüfungen behalten die Vorgaben, mit denen sie
              gestartet wurden.
            </p>
            <ProfileDetails profile={profile} />
          </div>
        );
      }}
    </QueryView>
  );
}

export function ProfileDetails({ profile }: { profile: ProfileOut }) {
  const { configuration: config } = profile;
  const rules = useRules().data ?? [];
  const ruleName = (code: string) => {
    const name = rules.find((rule) => rule.rule_code === code)?.name_de;
    return name ? `${code} ${name}` : code;
  };
  const list = (codes: string[]) =>
    codes.length === 0 ? (
      "Keine"
    ) : (
      <ul>
        {codes.map((code) => (
          <li key={code}>{ruleName(code)}</li>
        ))}
      </ul>
    );

  return (
    <div className="space-y-6">
      <Panel
        title={profile.name_de}
        description={profile.description_de}
        actions={profile.is_builtin && <Badge>Mitgeliefert</Badge>}
      >
        <DetailList
          columns={4}
          items={[
            { label: "Mindestscore", value: formatScore(config.minimum_score) },
            {
              label: "Zulässige Referenzverletzungen",
              value:
                config.max_reference_violation_percent === null
                  ? "Keine Grenze"
                  : `höchstens ${formatPercent(config.max_reference_violation_percent)}`,
            },
            {
              label: "Höchstalter der Datensätze",
              value:
                config.max_record_age_days === null
                  ? "Keine Grenze"
                  : `${formatCount(config.max_record_age_days)} Tage`,
            },
            {
              label: "Blockierende Schweregrade",
              value:
                config.blocking_severities.length === 0 ? (
                  "Keine"
                ) : (
                  <span className="flex flex-wrap gap-1">
                    {config.blocking_severities.map((severity) => (
                      <SeverityBadge key={severity} value={severity} />
                    ))}
                  </span>
                ),
            },
            { label: "Regeln, die immer blockieren", value: list(config.blocking_rules) },
            { label: "Regeln, die nur warnen", value: list(config.warning_rules) },
            { label: "Grenzwerte je Regel", value: <Thresholds config={config} ruleName={ruleName} /> },
          ]}
        />
      </Panel>
      <div className="grid gap-6 xl:grid-cols-2 xl:items-start">
        <Weights config={config} />
        <RequiredFields config={config} />
      </div>
    </div>
  );
}

function Thresholds({ config, ruleName }: { config: ProfileConfig; ruleName: (code: string) => string }) {
  const entries = Object.entries(config.rule_thresholds);
  if (entries.length === 0) return "Keine";
  return (
    <ul>
      {entries.map(([code, threshold]) => {
        const limits = [
          threshold.max_findings !== null && `höchstens ${formatCount(threshold.max_findings)} Befunde`,
          threshold.max_percent !== null && `höchstens ${formatPercent(threshold.max_percent)}`,
        ].filter(Boolean);
        return (
          <li key={code}>
            {ruleName(code)}: {limits.join(" und ") || "ohne Grenze"}
          </li>
        );
      })}
    </ul>
  );
}

function Weights({ config }: { config: ProfileConfig }) {
  const sum = WEIGHT_KEYS.reduce((total, key) => total + config.weights[key], 0);
  return (
    <Panel title="Gewichte des Scores" flush>
      <DataTable
        label="Gewichte des Scores"
        head={
          <>
            <Th>Bestandteil</Th>
            <Th numeric>Gewicht</Th>
            <Th numeric>Anteil</Th>
          </>
        }
      >
        {WEIGHT_KEYS.map((key) => (
          <tr key={key}>
            <Td>{WEIGHT_LABELS[key]}</Td>
            <Td numeric>{formatNumber(config.weights[key])}</Td>
            <Td numeric>{formatPercent((config.weights[key] / sum) * 100)}</Td>
          </tr>
        ))}
      </DataTable>
    </Panel>
  );
}

function RequiredFields({ config }: { config: ProfileConfig }) {
  const fieldLabel = useFieldLabel();
  const rows = ENTITY_TYPES.filter(
    (type) => config.required_entities.includes(type) || (config.required_fields[type]?.length ?? 0) > 0,
  );
  return (
    <Panel title="Pflichtdaten" flush={rows.length > 0}>
      {rows.length === 0 ? (
        <p className="text-ink-soft">Dieses Profil verlangt keine bestimmten Objekttypen oder Felder.</p>
      ) : (
        <DataTable
          label="Pflichtdaten"
          head={
            <>
              <Th>Objekttyp</Th>
              <Th>Erforderlich</Th>
              <Th>Pflichtfelder</Th>
            </>
          }
        >
          {rows.map((type) => (
            <tr key={type}>
              <Td className="whitespace-nowrap">{ENTITY_LABELS[type]}</Td>
              <Td>{config.required_entities.includes(type) ? "Ja" : "Nein"}</Td>
              <Td>
                {(config.required_fields[type] ?? []).map((field) => fieldLabel(type, field)).join(", ") || "Keine"}
              </Td>
            </tr>
          ))}
        </DataTable>
      )}
    </Panel>
  );
}
