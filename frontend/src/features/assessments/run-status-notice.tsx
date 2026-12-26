"use client";

import { Notice } from "@/components/ui/states";
import { isActive } from "@/features/assessments/queries";
import { formatDateTime } from "@/lib/format";
import type { AssessmentOut } from "@/types/api";

/** Tells about a running or failed newest run. Finished runs speak through their results. */
export function RunStatusNotice({ run }: { run: AssessmentOut | undefined }) {
  if (run && isActive(run.status)) {
    return (
      <Notice
        live
        className="mb-6"
        title={run.status === "queued" ? "Prüfung wartet auf die Verarbeitung" : "Prüfung läuft"}
      >
        Version {run.snapshot_version} mit dem Profil „{run.profile_name}“, angefordert am{" "}
        {formatDateTime(run.created_at)}. Die Ergebnisse erscheinen automatisch.
      </Notice>
    );
  }
  if (run?.status === "failed") {
    return (
      <Notice tone="error" live className="mb-6" title="Die letzte Prüfung ist fehlgeschlagen">
        {run.error_message ?? "Es liegt keine nähere Beschreibung vor."} Frühere Ergebnisse bleiben unverändert.
      </Notice>
    );
  }
  return null;
}
