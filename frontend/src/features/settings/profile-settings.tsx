"use client";

import { CopyPlus, Pencil } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { QueryView } from "@/components/ui/query-view";
import { useProfiles } from "@/features/assessments/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { ProfileDetails } from "@/features/readiness/profile-view";
import { useCan } from "@/features/session/session";
import { ProfileForm } from "@/features/settings/profile-form";

export function ProfileSettings() {
  const profiles = useProfiles();
  const mayEdit = useCan()("profile:edit");
  const [selected, setSelected] = useState("");
  const [mode, setMode] = useState<"edit" | "copy" | null>(null);
  return (
    <QueryView query={profiles} rows={6}>
      {(items) => {
        const profile = items.find((item) => item.id === selected) ?? items[0];
        if (!profile) return <p className="text-ink-soft">Es ist kein Migrationsprofil angelegt.</p>;
        return (
          <div className="space-y-6">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div className="w-full max-w-lg">
                <FilterSelect
                  label="Migrationsprofil"
                  value={profile.id}
                  onChange={setSelected}
                  options={items.map((item) => [item.id, item.name_de])}
                />
              </div>
              {mayEdit && (
                <div className="flex flex-wrap gap-2">
                  <Button icon={CopyPlus} onClick={() => setMode("copy")}>
                    Als neues Profil kopieren
                  </Button>
                  <Button icon={Pencil} onClick={() => setMode("edit")}>
                    Profil bearbeiten
                  </Button>
                </div>
              )}
            </div>
            <ProfileDetails profile={profile} />
            <Dialog
              open={mode !== null}
              onClose={() => setMode(null)}
              title={mode === "copy" ? "Neues Migrationsprofil" : "Migrationsprofil bearbeiten"}
              wide
            >
              <ProfileForm
                profile={profile}
                copy={mode === "copy"}
                onClose={() => setMode(null)}
                onSaved={(saved) => {
                  setSelected(saved.id);
                  setMode(null);
                }}
              />
            </Dialog>
          </div>
        );
      }}
    </QueryView>
  );
}
