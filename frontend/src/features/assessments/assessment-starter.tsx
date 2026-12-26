"use client";

import { Play } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { ErrorNotice, Skeleton } from "@/components/ui/states";
import { useProfiles } from "@/features/assessments/queries";
import { useDatasetDetail } from "@/features/datasets/queries";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatDate } from "@/lib/format";
import { SNAPSHOT_KIND_LABELS } from "@/lib/labels";
import type { AssessmentCreate, AssessmentOut, ProfileOut, SnapshotOut } from "@/types/api";

const DEFAULT_PROFILE = "selected_master_data_transfer";

interface StarterProps {
  datasetId: string;
  /** Preselected version; default is the newest one. */
  snapshotId?: string;
  onStarted: (run: AssessmentOut) => void;
}

export function AssessmentStarter({ datasetId, snapshotId, onStarted }: StarterProps) {
  // Someone else may have added a version meanwhile. A cached list would preselect the outdated one.
  const dataset = useDatasetDetail(datasetId, { staleTime: 0 });
  const profiles = useProfiles();
  const error = dataset.error ?? profiles.error;
  if (error) return <ErrorNotice error={error} />;
  if (!dataset.data || !dataset.isFetchedAfterMount || !profiles.data) return <Skeleton rows={3} className="px-0" />;

  const snapshots = dataset.data.snapshots.toSorted((a, b) => b.version - a.version);
  const initial = snapshots.find((item) => item.id === snapshotId) ?? snapshots[0];
  if (!initial) {
    return <p>Dieser Datenbestand enthält noch keine übernommene Version. Schließen Sie zuerst einen Import ab.</p>;
  }
  return (
    <StarterForm
      key={initial.id}
      snapshots={snapshots}
      profiles={profiles.data}
      initialSnapshotId={initial.id}
      onStarted={onStarted}
    />
  );
}

interface StarterFormProps {
  snapshots: SnapshotOut[];
  profiles: ProfileOut[];
  initialSnapshotId: string;
  onStarted: (run: AssessmentOut) => void;
}

function StarterForm({ snapshots, profiles, initialSnapshotId, onStarted }: StarterFormProps) {
  const [snapshotId, setSnapshotId] = useState(initialSnapshotId);
  const [profileId, setProfileId] = useState(
    () => (profiles.find((item) => item.code === DEFAULT_PROFILE) ?? profiles[0])?.id ?? "",
  );
  const [asOf, setAsOf] = useState("");
  const profile = profiles.find((item) => item.id === profileId);

  const start = useApiMutation({
    mutationFn: (payload: AssessmentCreate) => api.post<AssessmentOut>("/assessments", payload),
    invalidates: [KEYS.assessments, KEYS.dashboard, KEYS.readiness],
    success: "Die Prüfung wurde gestartet.",
    onSuccess: onStarted,
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    start.mutate({
      snapshot_id: snapshotId,
      profile_id: profileId,
      ...(asOf && { as_of_date: asOf }),
    });
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Version">
          {(control) => (
            <Select {...control} value={snapshotId} onChange={(event) => setSnapshotId(event.target.value)}>
              {snapshots.map((item) => (
                <option key={item.id} value={item.id}>
                  Version {item.version} ({SNAPSHOT_KIND_LABELS[item.kind]}, {formatDate(item.created_at)})
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Stichtag" hint="Leer lassen für das heutige Datum.">
          {(control) => (
            <Input {...control} type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} />
          )}
        </Field>
      </div>
      <Field label="Migrationsprofil" hint={profile?.description_de}>
        {(control) => (
          <Select {...control} value={profileId} onChange={(event) => setProfileId(event.target.value)}>
            {profiles.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name_de}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {start.error && <ErrorNotice error={start.error} />}
      <Button type="submit" variant="primary" icon={Play} pending={start.isPending} disabled={!profileId}>
        Prüfung starten
      </Button>
    </form>
  );
}

interface StartDialogProps extends StarterProps {
  open: boolean;
  onClose: () => void;
}

export function StartAssessmentDialog({ open, onClose, ...props }: StartDialogProps) {
  return (
    <Dialog open={open} onClose={onClose} title="Neue Prüfung">
      <AssessmentStarter {...props} />
    </Dialog>
  );
}
