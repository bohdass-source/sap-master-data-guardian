"use client";

import { useQuery } from "@tanstack/react-query";
import { Badge, SeverityBadge } from "@/components/ui/badge";
import { Dialog } from "@/components/ui/dialog";
import { JsonBlock } from "@/components/ui/json-block";
import { DetailList } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { useRules } from "@/features/issues/queries";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import { formatDateTime } from "@/lib/format";
import { CATEGORY_LABELS, ENTITY_LABELS } from "@/lib/labels";
import type { RuleOut, RuleVersionOut } from "@/types/api";

export function RuleDialog({ ruleCode, onClose }: { ruleCode: string | null; onClose: () => void }) {
  const rules = useRules();
  return (
    <Dialog open={ruleCode !== null} onClose={onClose} title={`Regel ${ruleCode ?? ""}`} wide>
      <QueryView query={rules}>
        {(items) => {
          const rule = items.find((item) => item.rule_code === ruleCode);
          return rule ? <RuleContent rule={rule} /> : <p>Diese Regel gibt es nicht mehr.</p>;
        }}
      </QueryView>
    </Dialog>
  );
}

function RuleContent({ rule }: { rule: RuleOut }) {
  const versions = useQuery({
    queryKey: [KEYS.rules, "versions", rule.rule_code],
    queryFn: ({ signal }) => api.get<RuleVersionOut[]>(`/rules/${rule.rule_code}/versions`, undefined, signal),
  });
  return (
    <div className="space-y-6">
      <div>
        <p className="text-base font-semibold">{rule.name_de}</p>
        <p className="mt-1">{rule.description_de}</p>
      </div>
      <DetailList
        columns={2}
        items={[
          { label: "Schweregrad", value: <SeverityBadge value={rule.severity} /> },
          { label: "Status", value: rule.enabled ? <Badge tone="good">Aktiv</Badge> : <Badge>Inaktiv</Badge> },
          { label: "Kategorie", value: CATEGORY_LABELS[rule.category] },
          { label: "Objekttypen", value: rule.entity_types.map((type) => ENTITY_LABELS[type]).join(", ") },
        ]}
      />
      <div>
        <h3 className="mb-1 font-semibold">Anleitung zur Bereinigung</h3>
        <p>{rule.remediation_guidance}</p>
      </div>
      <div>
        <h3 className="mb-1 font-semibold">Konfiguration (Version {rule.rule_version})</h3>
        <JsonBlock value={rule.configuration} label={`Konfiguration der Regel ${rule.rule_code}`} />
      </div>
      <div>
        <h3 className="mb-1 font-semibold">Versionen</h3>
        <QueryView query={versions} rows={2}>
          {(items) => (
            <ul className="space-y-1">
              {items.map((item) => (
                <li key={item.version} className="flex flex-wrap items-center gap-2">
                  Version {item.version} vom {formatDateTime(item.created_at)}{item.version === rule.rule_version && " (aktuell)"}
                  <SeverityBadge value={item.severity} />
                </li>
              ))}
            </ul>
          )}
        </QueryView>
      </div>
    </div>
  );
}
