"use client";

import { PageHeader } from "@/components/ui/panel";
import { Tabs } from "@/components/ui/tabs";
import { useCan } from "@/features/session/session";
import { AccountPanel } from "@/features/settings/account-panel";
import { AuditLog } from "@/features/settings/audit-log";
import { ProfileSettings } from "@/features/settings/profile-settings";
import { RuleSettings } from "@/features/settings/rule-settings";
import { UserManagement } from "@/features/settings/user-management";
import { oneOf, useUrlState } from "@/lib/url-state";

const VIEWS = [
  { id: "konto", label: "Mein Konto" },
  { id: "regeln", label: "Regeln" },
  { id: "profile", label: "Migrationsprofile" },
  { id: "benutzer", label: "Benutzer", permission: "user:manage" },
  { id: "protokoll", label: "Protokoll", permission: "audit:read" },
] as const;

export function SettingsView() {
  const can = useCan();
  const { get, update } = useUrlState();
  const visible = VIEWS.filter((view) => !("permission" in view) || can(view.permission));
  const active =
    oneOf(
      get("ansicht"),
      visible.map((view) => view.id),
    ) || "konto";

  return (
    <>
      <PageHeader title="Einstellungen" description="Konto, Prüfregeln und Migrationsprofile" />
      <Tabs
        label="Bereich der Einstellungen"
        items={visible}
        active={active}
        onChange={(next) => update({ ansicht: next === "konto" ? null : next, seite: null, aktion: null })}
      >
        {active === "konto" && <AccountPanel />}
        {active === "regeln" && <RuleSettings />}
        {active === "profile" && <ProfileSettings />}
        {active === "benutzer" && <UserManagement />}
        {active === "protokoll" && <AuditLog />}
      </Tabs>
    </>
  );
}
