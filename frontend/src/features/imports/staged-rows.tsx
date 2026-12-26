"use client";

import { Check, X } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { QueryView } from "@/components/ui/query-view";
import { DataTable, Pagination, Td, Th } from "@/components/ui/table";
import { useFieldLabel } from "@/features/datasets/queries";
import { useImportRows } from "@/features/imports/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { formatCount } from "@/lib/format";
import { oneOf } from "@/lib/url-state";
import type { ImportFileOut, JsonValue, RowStatus } from "@/types/api";

const STATUSES: readonly RowStatus[] = ["valid", "rejected"];

function cellText(value: JsonValue | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

/** The uploaded values as they are in the file, with the reason why a row was rejected. */
export function StagedRows({ importId, file }: { importId: string; file: ImportFileOut }) {
  const [status, setStatus] = useState<RowStatus | "">(file.rejected_count > 0 ? "rejected" : "");
  const [page, setPage] = useState(1);
  const rows = useImportRows(importId, file.id, status, page);
  const fieldLabel = useFieldLabel();

  return (
    <div className="border-t border-line">
      <div className="w-full max-w-60 p-4">
        <FilterSelect
          label="Zeilen"
          value={status}
          onChange={(value) => {
            setStatus(oneOf(value, STATUSES));
            setPage(1);
          }}
          options={[
            ["", "Alle Zeilen"],
            ["valid", "Nur gültige"],
            ["rejected", "Nur abgelehnte"],
          ]}
        />
      </div>
      <QueryView query={rows}>
        {(data) => (
          <>
            <DataTable
              label={`Zeilen von ${file.filename}`}
              head={
                <>
                  <Th numeric>Zeile</Th>
                  <Th>Ergebnis</Th>
                  {file.source_columns.map((column) => (
                    <Th key={column} className="font-mono">
                      {column}
                    </Th>
                  ))}
                </>
              }
            >
              {data.items.map((row) => (
                <tr key={row.row_number}>
                  <Td numeric>{formatCount(row.row_number)}</Td>
                  <Td className="min-w-56">
                    {row.status === "valid" ? (
                      <Badge tone="good" icon={Check}>
                        Gültig
                      </Badge>
                    ) : (
                      <Badge tone="high" icon={X}>
                        Abgelehnt
                      </Badge>
                    )}
                    {row.errors.length > 0 && (
                      <ul className="mt-1 space-y-0.5 text-xs">
                        {row.errors.map((error) => (
                          <li key={`${error.field}-${error.code}`}>
                            {error.field && file.entity_type && (
                              <strong>{fieldLabel(file.entity_type, error.field)}: </strong>
                            )}
                            {error.message_de}
                          </li>
                        ))}
                      </ul>
                    )}
                  </Td>
                  {file.source_columns.map((column) => (
                    <Td key={column} className="whitespace-nowrap">
                      {cellText(row.raw[column])}
                    </Td>
                  ))}
                </tr>
              ))}
            </DataTable>
            <Pagination
              label="Zeilen"
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              onPage={setPage}
            />
          </>
        )}
      </QueryView>
    </div>
  );
}
