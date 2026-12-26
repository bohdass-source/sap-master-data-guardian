"use client";

import { DetailList, Panel } from "@/components/ui/panel";
import { useSession } from "@/features/session/session";
import { formatDateTime } from "@/lib/format";
import { ROLE_LABELS } from "@/lib/labels";
import type { Permission } from "@/types/api";

const PERMISSION_LABELS: Record<Permission, string> = {
  "dataset:read": "Freigegebene Datenbestände ansehen",
  "dataset:import": "Daten importieren",
  "dataset:delete": "Datenbestände löschen",
  "pii:read": "Personenbezogene Daten unmaskiert ansehen",
  "dataset:read_all": "Alle Datenbestände ansehen",
  "assessment:run": "Prüfungen starten",
  "issue:edit": "Befunde zuweisen, kommentieren und in Prüfung nehmen",
  "issue:decide": "Über Befunde und Korrekturvorschläge entscheiden",
  "correction:propose": "Korrekturen vorschlagen",
  "correction:apply": "Bereinigte Versionen erstellen",
  "duplicate:review": "Über Dubletten entscheiden",
  "profile:edit": "Migrationsprofile bearbeiten",
  "mapping:edit": "Mapping bearbeiten",
  "rule:edit": "Prüfregeln bearbeiten",
  "report:read": "Berichte ansehen und herunterladen",
  "report:generate": "Berichte erstellen",
  "ai:use": "KI-Assistenten verwenden",
  "audit:read": "Protokoll einsehen",
  "user:manage": "Benutzer verwalten",
};

export function AccountPanel() {
  const session = useSession();
  return (
    <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
      <Panel title="Konto und Sitzung">
        <DetailList
          columns={2}
          items={[
            { label: "Name", value: session.display_name },
            { label: "Benutzername", value: <span className="font-mono">{session.username}</span> },
            { label: "Rolle", value: ROLE_LABELS[session.role] },
            { label: "Kontotyp", value: session.is_demo ? "Demo-Konto" : "Persönliches Konto" },
            { label: "Sitzung gültig bis", value: formatDateTime(session.expires_at) },
          ]}
        />
      </Panel>
      <Panel title="Ihre Berechtigungen" description="Sie ergeben sich aus der Rolle.">
        <ul className="list-disc space-y-1 pl-4">
          {session.permissions.map((permission) => (
            <li key={permission}>{PERMISSION_LABELS[permission]}</li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
