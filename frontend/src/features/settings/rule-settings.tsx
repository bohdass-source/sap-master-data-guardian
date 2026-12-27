"use client";

import { Pencil } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Badge, SeverityBadge } from "@/components/ui/badge";
import { Button, TEXT_LINK } from "@/components/ui/button";
import { Dialog, DialogActions } from "@/components/ui/dialog";
import { Choice, Field, Select, Textarea } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { useRules } from "@/features/issues/queries";
import { RuleDialog } from "@/features/quality/rule-dialog";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { CATEGORY_LABELS, SEVERITY_LABELS } from "@/lib/labels";
import { oneOf } from "@/lib/url-state";
import { type JsonObject, type RuleOut, type RuleUpdate, SEVERITIES } from "@/types/api";

export function RuleSettings() {
  const rules = useRules();
  const mayEdit = useCan()("rule:edit");
  const [viewing, setViewing] = useState<string | null>(null);
  const [editing, setEditing] = useState<RuleOut | null>(null);
  return (
    <Panel
      title="Prüfregeln"
      description={
        mayEdit
          ? "Änderungen gelten ab der nächsten Prüfung. Schweregrad und Konfiguration werden versioniert, das Ein- und Ausschalten steht im Protokoll."
          : "Nur die SAP-Beratung und die Administration können Regeln ändern."
      }
      flush
    >
      <QueryView query={rules} rows={8}>
        {(items) => (
          <DataTable
            label="Prüfregeln"
            head={
              <>
                <Th>Regel</Th>
                <Th>Kategorie</Th>
                <Th>Schweregrad</Th>
                <Th>Status</Th>
                <Th numeric>Version</Th>
                {mayEdit && <Th>Aktion</Th>}
              </>
            }
          >
            {items.map((rule) => (
              <tr key={rule.rule_code}>
                <Td className="min-w-64">
                  <button
                    type="button"
                    className={`${TEXT_LINK} text-left`}
                    aria-label={`Regel ${rule.rule_code} ${rule.name_de} ansehen`}
                    onClick={() => setViewing(rule.rule_code)}
                  >
                    {rule.rule_code} {rule.name_de}
                  </button>
                </Td>
                <Td className="whitespace-nowrap">{CATEGORY_LABELS[rule.category]}</Td>
                <Td>
                  <SeverityBadge value={rule.severity} />
                </Td>
                <Td>{rule.enabled ? <Badge tone="good">Aktiv</Badge> : <Badge>Inaktiv</Badge>}</Td>
                <Td numeric>{rule.rule_version}</Td>
                {mayEdit && (
                  <Td>
                    <Button
                      size="sm"
                      icon={Pencil}
                      aria-label={`Regel ${rule.rule_code} bearbeiten`}
                      onClick={() => setEditing(rule)}
                    >
                      Bearbeiten
                    </Button>
                  </Td>
                )}
              </tr>
            ))}
          </DataTable>
        )}
      </QueryView>
      <RuleDialog ruleCode={viewing} onClose={() => setViewing(null)} />
      <Dialog
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={`Regel ${editing?.rule_code ?? ""} bearbeiten`}
        wide
      >
        {editing && <RuleForm rule={editing} onClose={() => setEditing(null)} />}
      </Dialog>
    </Panel>
  );
}

function parseConfiguration(text: string): JsonObject | null {
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as JsonObject) : null;
  } catch {
    return null;
  }
}

function RuleForm({ rule, onClose }: { rule: RuleOut; onClose: () => void }) {
  const [enabled, setEnabled] = useState(rule.enabled);
  const [severity, setSeverity] = useState(rule.severity);
  const [text, setText] = useState(() => JSON.stringify(rule.configuration, null, 2));
  const configuration = parseConfiguration(text);
  const save = useApiMutation({
    mutationFn: (payload: RuleUpdate) => api.patch<RuleOut>(`/rules/${rule.rule_code}`, payload),
    invalidates: [KEYS.rules],
    success: `Regel ${rule.rule_code} wurde gespeichert.`,
    onSuccess: onClose,
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (configuration) save.mutate({ enabled, severity, configuration });
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-ink-soft">{rule.name_de}</p>
      <Choice
        label="Regel ist aktiv"
        hint="Inaktive Regeln werden bei Prüfungen übersprungen."
        checked={enabled}
        onChange={(event) => setEnabled(event.target.checked)}
      />
      <Field label="Schweregrad" className="max-w-60">
        {(control) => (
          <Select
            {...control}
            value={severity}
            onChange={(event) => setSeverity(oneOf(event.target.value, SEVERITIES) || severity)}
          >
            {SEVERITIES.map((item) => (
              <option key={item} value={item}>
                {SEVERITY_LABELS[item]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field
        label="Konfiguration (JSON)"
        error={configuration ? null : "Das ist kein gültiges JSON-Objekt. Prüfen Sie Klammern, Kommas und Anführungszeichen."}
      >
        {(control) => (
          <Textarea
            {...control}
            rows={10}
            spellCheck={false}
            className="font-mono"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        )}
      </Field>
      <Button size="sm" onClick={() => setText(JSON.stringify(rule.default_configuration, null, 2))}>
        Standardwerte einsetzen
      </Button>
      {save.error && <ErrorNotice error={save.error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={save.isPending} disabled={!configuration}>
          Regel speichern
        </Button>
      </DialogActions>
    </form>
  );
}
