"use client";

import { FilePen } from "lucide-react";
import { Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState } from "@/components/ui/states";
import { Pagination } from "@/components/ui/table";
import { FilterSelect } from "@/features/issues/issue-list";
import { ProposalItem } from "@/features/issues/proposals";
import { useProposals } from "@/features/issues/queries";
import { PROPOSAL_STATUS_LABELS } from "@/lib/labels";
import { oneOf, pageFrom, useUrlState } from "@/lib/url-state";
import { PROPOSAL_STATUSES } from "@/types/api";

const FILTERS = ["alle", ...PROPOSAL_STATUSES] as const;

/** Every proposed change of a data set, whether it belongs to a finding or not. */
export function ProposalList({ datasetId }: { datasetId: string }) {
  const { get, update } = useUrlState();
  const status = oneOf(get("vorschlagsstatus"), FILTERS) || "proposed";
  const proposals = useProposals({
    dataset_id: datasetId,
    status: status === "alle" ? undefined : [status],
    page: pageFrom(get("seite")),
    page_size: 20,
  });

  return (
    <Panel
      title="Änderungsvorschläge"
      description="Alle vorgeschlagenen Werte dieses Datenbestands. Wirksam wird ein Vorschlag nach der Freigabe durch eine zweite Person mit der nächsten bereinigten Version."
    >
      <div className="mb-4 max-w-xs">
        <FilterSelect
          label="Status"
          value={status}
          onChange={(value) => update({ vorschlagsstatus: value === "proposed" ? null : value, seite: null })}
          options={FILTERS.map((item) => [item, item === "alle" ? "Alle" : PROPOSAL_STATUS_LABELS[item]])}
        />
      </div>
      <QueryView query={proposals} rows={5}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState icon={FilePen} title="Keine Vorschläge mit diesem Status">
              Vorschläge entstehen an einem Befund oder unter „Datensätze“ an einer Zeile der neuesten Version.
            </EmptyState>
          ) : (
            <>
              <ul className="mb-4 space-y-3">
                {data.items.map((proposal) => (
                  <ProposalItem key={proposal.id} proposal={proposal} showRecord />
                ))}
              </ul>
              <Pagination
                label="Änderungsvorschläge"
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                onPage={(next) => update({ seite: next === 1 ? null : String(next) })}
              />
            </>
          )
        }
      </QueryView>
    </Panel>
  );
}
