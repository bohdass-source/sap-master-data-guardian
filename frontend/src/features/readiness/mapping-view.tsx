"use client";

import { Pencil } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { MappingStatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { DetailList, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice } from "@/components/ui/states";
import { DataTable, Pagination, Td, Th } from "@/components/ui/table";
import { useFieldLabel } from "@/features/datasets/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { useMappings } from "@/features/readiness/queries";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatCount } from "@/lib/format";
import { ENTITY_LABELS, ENTITY_LABELS_SINGULAR, MAPPING_STATUS_LABELS } from "@/lib/labels";
import { oneOf } from "@/lib/url-state";
import {
  ENTITY_TYPES,
  type EntityType,
  MAPPING_STATUSES,
  type MappingEntry,
  type MappingProfileOut,
  type MappingStatus,
} from "@/types/api";

const PAGE_SIZE = 20;

export function MappingView() {
  const mappings = useMappings();
  return (
    <QueryView query={mappings} rows={6}>
      {(profiles) =>
        profiles.length === 0 ? (
          <p className="text-ink-soft">Es ist kein Mapping-Profil angelegt.</p>
        ) : (
          <div className="space-y-6">
            {profiles.map((profile) => (
              <MappingProfile key={profile.id} profile={profile} />
            ))}
          </div>
        )
      }
    </QueryView>
  );
}

function MappingProfile({ profile }: { profile: MappingProfileOut }) {
  const can = useCan();
  const fieldLabel = useFieldLabel();
  const [entityType, setEntityType] = useState<EntityType | "">("");
  const [status, setStatus] = useState<MappingStatus | "">("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<MappingEntry | null>(null);
  const visible = profile.entries.filter(
    (entry) => (!entityType || entry.entity_type === entityType) && (!status || entry.status === status),
  );

  return (
    <Panel title={profile.name_de} description={profile.description_de} flush>
      <div className="space-y-4 px-4 pb-4">
        <DetailList
          columns={4}
          items={MAPPING_STATUSES.map((item) => ({
            label: MAPPING_STATUS_LABELS[item],
            value: <span className="text-lg font-semibold">{formatCount(profile.status_counts[item] ?? 0)}</span>,
          }))}
        />
        <div className="grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
          <FilterSelect
            label="Objekttyp"
            value={entityType}
            onChange={(value) => {
              setEntityType(oneOf(value, ENTITY_TYPES));
              setPage(1);
            }}
            options={[["", "Alle"], ...ENTITY_TYPES.map((type) => [type, ENTITY_LABELS[type]] as const)]}
          />
          <FilterSelect
            label="Status"
            value={status}
            onChange={(value) => {
              setStatus(oneOf(value, MAPPING_STATUSES));
              setPage(1);
            }}
            options={[["", "Alle"], ...MAPPING_STATUSES.map((item) => [item, MAPPING_STATUS_LABELS[item]] as const)]}
          />
        </div>
      </div>
      <DataTable
        label={`Zuordnungen in ${profile.name_de}`}
        head={
          <>
            <Th>Quellfeld</Th>
            <Th>Zielobjekt</Th>
            <Th>Zielfeld</Th>
            <Th>Umwandlung</Th>
            <Th>Status</Th>
            {can("mapping:edit") && <Th>Aktion</Th>}
          </>
        }
      >
        {visible.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((entry) => (
          <tr key={`${entry.entity_type}.${entry.source_field}`}>
            <Td className="min-w-44">
              {fieldLabel(entry.entity_type, entry.source_field)}
              <span className="block text-xs text-ink-soft">{ENTITY_LABELS_SINGULAR[entry.entity_type]}</span>
            </Td>
            <Td className="min-w-44">{entry.target_object || "Offen"}</Td>
            <Td className="min-w-32">{entry.target_field || "Offen"}</Td>
            <Td className="min-w-44">{entry.transformation || "Offen"}</Td>
            <Td>
              <MappingStatusBadge value={entry.status} />
              {entry.note && <span className="mt-1 block max-w-60 text-xs text-ink-soft">{entry.note}</span>}
            </Td>
            {can("mapping:edit") && (
              <Td>
                <Button
                  size="sm"
                  icon={Pencil}
                  aria-label={`Zuordnung für ${fieldLabel(entry.entity_type, entry.source_field)} (${ENTITY_LABELS_SINGULAR[entry.entity_type]}) bearbeiten`}
                  onClick={() => setEditing(entry)}
                >
                  Bearbeiten
                </Button>
              </Td>
            )}
          </tr>
        ))}
      </DataTable>
      <Pagination label="Zuordnungen" page={page} pageSize={PAGE_SIZE} total={visible.length} onPage={setPage} />
      <Dialog open={editing !== null} onClose={() => setEditing(null)} title="Zuordnung bearbeiten">
        {editing && <EntryForm profile={profile} entry={editing} onClose={() => setEditing(null)} />}
      </Dialog>
    </Panel>
  );
}

interface EntryFormProps {
  profile: MappingProfileOut;
  entry: MappingEntry;
  onClose: () => void;
}

function EntryForm({ profile, entry, onClose }: EntryFormProps) {
  const fieldLabel = useFieldLabel();
  const [draft, setDraft] = useState(entry);
  const save = useApiMutation({
    mutationFn: (changed: MappingEntry) =>
      api.patch<MappingProfileOut>(`/migration/mappings/${profile.id}`, {
        entries: profile.entries.map((item) =>
          item.entity_type === changed.entity_type && item.source_field === changed.source_field ? changed : item,
        ),
      }),
    invalidates: [KEYS.mappings],
    success: "Die Zuordnung wurde gespeichert.",
    onSuccess: onClose,
  });
  const change = (part: Partial<MappingEntry>) => setDraft({ ...draft, ...part });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    save.mutate(draft);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-ink-soft">
        {ENTITY_LABELS_SINGULAR[entry.entity_type]}, {fieldLabel(entry.entity_type, entry.source_field)}
      </p>
      <Field label="Zielobjekt" hint="Bezeichnung aus Ihrem Projekt, abhängig von Release und Migrationsansatz">
        {(control) => (
          <Input
            {...control}
            value={draft.target_object}
            maxLength={120}
            onChange={(event) => change({ target_object: event.target.value })}
          />
        )}
      </Field>
      <Field label="Zielfeld">
        {(control) => (
          <Input
            {...control}
            value={draft.target_field}
            maxLength={120}
            onChange={(event) => change({ target_field: event.target.value })}
          />
        )}
      </Field>
      <Field label="Umwandlung">
        {(control) => (
          <Input
            {...control}
            value={draft.transformation}
            maxLength={500}
            onChange={(event) => change({ transformation: event.target.value })}
          />
        )}
      </Field>
      <Field label="Status">
        {(control) => (
          <Select
            {...control}
            value={draft.status}
            onChange={(event) => change({ status: oneOf(event.target.value, MAPPING_STATUSES) || draft.status })}
          >
            {MAPPING_STATUSES.map((item) => (
              <option key={item} value={item}>
                {MAPPING_STATUS_LABELS[item]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Notiz">
        {(control) => (
          <Textarea
            {...control}
            value={draft.note}
            maxLength={1000}
            onChange={(event) => change({ note: event.target.value })}
          />
        )}
      </Field>
      {save.error && <ErrorNotice error={save.error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Speichern
        </Button>
      </DialogActions>
    </form>
  );
}
