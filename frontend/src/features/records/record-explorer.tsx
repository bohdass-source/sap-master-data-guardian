"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { SearchX, Trash2, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, ReadinessBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Dialog, DialogActions } from "@/components/ui/dialog";
import { Choice } from "@/components/ui/field";
import { DetailList, PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { SearchField } from "@/components/ui/search-field";
import { EmptyState, ErrorNotice } from "@/components/ui/states";
import { DataTable, Pagination, Td, Th } from "@/components/ui/table";
import { useRuns } from "@/features/assessments/queries";
import { rememberDataset } from "@/features/datasets/dataset-context";
import { useCatalog, useDatasetDetail, useDirectory } from "@/features/datasets/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { FieldValue } from "@/features/records/record-fields";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS, RESULT_KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatCount, formatDateTime, formatScore } from "@/lib/format";
import { ENTITY_LABELS, SNAPSHOT_KIND_LABELS } from "@/lib/labels";
import { oneOf, pageFrom, useUrlState } from "@/lib/url-state";
import {
  type CatalogEntity,
  type DatasetDetail,
  ENTITY_TYPES,
  type RecordsPage,
  type SnapshotOut,
} from "@/types/api";

export function RecordExplorer({ datasetId }: { datasetId: string }) {
  const dataset = useDatasetDetail(datasetId);
  useRuns(datasetId); // refreshes the result of the versions when a run ends
  const loaded = dataset.data !== undefined;
  useEffect(() => {
    if (loaded) rememberDataset(datasetId);
  }, [loaded, datasetId]);
  return (
    <QueryView query={dataset} rows={8}>
      {(data) => <ExplorerContent dataset={data} />}
    </QueryView>
  );
}

function ExplorerContent({ dataset }: { dataset: DatasetDetail }) {
  const can = useCan();
  const { get, update } = useUrlState();
  const [sharing, setSharing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const snapshots = dataset.snapshots.toSorted((a, b) => b.version - a.version);
  const snapshot = snapshots.find((item) => item.id === get("version")) ?? snapshots[0];

  return (
    <>
      <PageHeader
        title={dataset.name}
        description={dataset.description || `Verantwortlich: ${dataset.owner.display_name}`}
        actions={
          <>
            {dataset.can_share && (
              <Button icon={Users} onClick={() => setSharing(true)}>
                Zugriff verwalten
              </Button>
            )}
            {can("dataset:delete") && (
              <Button icon={Trash2} onClick={() => setDeleting(true)}>
                Datenbestand löschen
              </Button>
            )}
          </>
        }
      />
      <div className="space-y-6">
        <Panel title="Version" actions={dataset.is_synthetic && <Badge>Synthetische Daten</Badge>}>
          {snapshot ? (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:items-start">
              <FilterSelect
                label="Angezeigte Version"
                value={snapshot.id}
                onChange={(value) => update({ version: value, seite: null })}
                options={snapshots.map((item) => [
                  item.id,
                  `Version ${item.version} (${SNAPSHOT_KIND_LABELS[item.kind]})${item.label ? `: ${item.label}` : ""}`,
                ])}
              />
              <DetailList
                columns={4}
                items={[
                  { label: "Datensätze", value: formatCount(snapshot.total_records) },
                  { label: "Erstellt", value: formatDateTime(snapshot.created_at) },
                  { label: "Score bei Prüfung", value: formatScore(snapshot.latest_score) },
                  { label: "Bewertung bei Prüfung", value: <ReadinessBadge value={snapshot.readiness_status} /> },
                ]}
              />
            </div>
          ) : (
            <p className="text-ink-soft">Dieser Datenbestand enthält noch keine übernommene Version.</p>
          )}
        </Panel>
        {snapshot && <Records key={snapshot.id} datasetId={dataset.id} snapshot={snapshot} />}
      </div>
      <Dialog open={sharing} onClose={() => setSharing(false)} title="Zugriff verwalten">
        <SharingForm dataset={dataset} onClose={() => setSharing(false)} />
      </Dialog>
      <DeleteDialog dataset={dataset} open={deleting} onClose={() => setDeleting(false)} />
    </>
  );
}

function Records({ datasetId, snapshot }: { datasetId: string; snapshot: SnapshotOut }) {
  const can = useCan();
  const { get, update } = useUrlState();
  const catalog = useCatalog();
  // Not part of the URL: showing personal data must be a deliberate step every time.
  const [unmask, setUnmask] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const available = ENTITY_TYPES.filter((type) => (snapshot.record_counts[type] ?? 0) > 0);
  const entityType = oneOf(get("objekttyp"), ENTITY_TYPES) || (available[0] ?? "business_partners");
  const search = get("suche");
  const page = pageFrom(get("seite"));
  const records = useQuery({
    queryKey: [KEYS.records, datasetId, snapshot.id, entityType, search, page, unmask],
    queryFn: ({ signal }) =>
      api.get<RecordsPage>(
        `/datasets/${datasetId}/snapshots/${snapshot.id}/records`,
        { entity_type: entityType, search, page, page_size: 25, unmask: unmask || undefined },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
  const onSearch = useCallback((value: string) => update({ suche: value, seite: null }), [update]);
  const entity = catalog.data?.find((item) => item.type === entityType);

  return (
    <Panel
      title="Datensätze"
      description={
        unmask
          ? "Personenbezogene Angaben sind eingeblendet. Die Suche berücksichtigt sie nicht."
          : "Personenbezogene Angaben sind maskiert. Die Suche berücksichtigt sie nicht."
      }
      flush
      actions={
        can("pii:read") && (
          <Button onClick={() => (unmask ? setUnmask(false) : setConfirming(true))}>
            {unmask ? "Angaben wieder maskieren" : "Personenbezogene Daten einblenden"}
          </Button>
        )
      }
    >
      <div className="grid gap-3 px-4 pb-4 sm:grid-cols-2 lg:max-w-3xl">
        <FilterSelect
          label="Objekttyp"
          value={entityType}
          onChange={(value) => update({ objekttyp: value, suche: null, seite: null })}
          options={ENTITY_TYPES.map((type) => [
            type,
            `${ENTITY_LABELS[type]} (${formatCount(snapshot.record_counts[type] ?? 0)})`,
          ])}
        />
        <SearchField
          key={entityType}
          label="Suche"
          value={search}
          placeholder="Schlüssel oder Wert"
          onSearch={onSearch}
        />
      </div>
      {catalog.error && <ErrorNotice error={catalog.error} className="m-4" />}
      <QueryView query={records} rows={8}>
        {(data) =>
          data.total === 0 || data.entity_type !== entityType || !entity ? (
            <EmptyState icon={SearchX} title={data.total === 0 ? "Keine Datensätze gefunden" : "Daten werden geladen"}>
              {data.total === 0 &&
                (search
                  ? "Kein Datensatz passt zur Suche."
                  : "Diese Version enthält keine Datensätze dieses Objekttyps.")}
            </EmptyState>
          ) : (
            <>
              <RecordTable entity={entity} data={data} />
              <Pagination
                label="Datensätze"
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                onPage={(next) => update({ seite: next === 1 ? null : String(next) })}
              />
            </>
          )
        }
      </QueryView>
      <ConfirmDialog
        open={confirming}
        onClose={() => setConfirming(false)}
        title="Personenbezogene Daten einblenden"
        confirmLabel="Daten einblenden"
        pending={false}
        error={null}
        onConfirm={() => {
          setUnmask(true);
          setConfirming(false);
        }}
      >
        <p>Der Zugriff wird mit Ihrem Namen protokolliert. Blenden Sie die Daten nur ein, wenn Ihre Aufgabe es erfordert.</p>
      </ConfirmDialog>
    </Panel>
  );
}

function RecordTable({ entity, data }: { entity: CatalogEntity; data: RecordsPage }) {
  return (
    <DataTable
      label={`${entity.label_plural} der gewählten Version`}
      head={entity.fields.map((field) => (
        <Th key={field.name} numeric={field.type === "integer"}>
          {field.label}
          {data.masked_fields.includes(field.name) && <span className="block font-normal">maskiert</span>}
        </Th>
      ))}
    >
      {data.items.map((record) => (
        <tr key={String(record[entity.key])}>
          {entity.fields.map((field) => (
            <Td key={field.name} numeric={field.type === "integer"} className="whitespace-nowrap">
              <FieldValue field={field} value={record[field.name]} />
            </Td>
          ))}
        </tr>
      ))}
    </DataTable>
  );
}

function SharingForm({ dataset, onClose }: { dataset: DatasetDetail; onClose: () => void }) {
  const directory = useDirectory();
  const [selected, setSelected] = useState(() => new Set(dataset.shared_with.map((user) => user.id)));
  const save = useApiMutation({
    mutationFn: () => api.put<DatasetDetail>(`/datasets/${dataset.id}/access`, { user_ids: [...selected] }),
    invalidates: [KEYS.datasets],
    success: "Der Zugriff wurde gespeichert.",
    onSuccess: onClose,
  });

  function toggle(id: string) {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setSelected(next);
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <p className="mb-4 text-ink-soft">
        Verantwortlich ist {dataset.owner.display_name}. Administration und Revision sehen alle Datenbestände.
      </p>
      <QueryView query={directory}>
        {(users) => (
          <fieldset className="space-y-3">
            <legend className="mb-2 font-semibold">Zugriff für</legend>
            {users
              .filter((user) => user.id !== dataset.owner.id)
              .map((user) => (
                <Choice
                  key={user.id}
                  label={user.display_name}
                  checked={selected.has(user.id)}
                  onChange={() => toggle(user.id)}
                />
              ))}
          </fieldset>
        )}
      </QueryView>
      {save.error && <ErrorNotice error={save.error} className="mt-4" />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Zugriff speichern
        </Button>
      </DialogActions>
    </form>
  );
}

interface DeleteDialogProps {
  dataset: DatasetDetail;
  open: boolean;
  onClose: () => void;
}

function DeleteDialog({ dataset, open, onClose }: DeleteDialogProps) {
  const router = useRouter();
  const remove = useApiMutation({
    mutationFn: () => api.delete(`/datasets/${dataset.id}`),
    invalidates: [...RESULT_KEYS, KEYS.imports, KEYS.reports],
    success: `„${dataset.name}“ wurde gelöscht.`,
    onSuccess: () => router.replace("/"),
  });
  return (
    <ConfirmDialog
      open={open}
      onClose={onClose}
      title="Datenbestand löschen"
      confirmLabel="Datenbestand löschen"
      danger
      pending={remove.isPending}
      error={remove.error}
      onConfirm={() => remove.mutate()}
    >
      <p>
        „{dataset.name}“ mit {formatCount(dataset.snapshots.length)} Versionen, allen Befunden und Berichten ist danach
        nicht mehr zugänglich. Im Quellsystem wird nichts gelöscht.
      </p>
    </ConfirmDialog>
  );
}
