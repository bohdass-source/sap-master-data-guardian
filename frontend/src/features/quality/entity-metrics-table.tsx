"use client";

import Link from "next/link";
import { TEXT_LINK } from "@/components/ui/button";
import { DataTable, Td, Th } from "@/components/ui/table";
import { formatCount, formatPercent } from "@/lib/format";
import { ENTITY_LABELS } from "@/lib/labels";
import type { EntityMetrics } from "@/types/api";

interface EntityMetricsTableProps {
  entities: EntityMetrics[];
  /** The links must open the findings of the same run. */
  runId: string;
}

export function EntityMetricsTable({ entities, runId }: EntityMetricsTableProps) {
  return (
    <DataTable
      label="Kennzahlen je Objekttyp"
      head={
        <>
          <Th>Objekttyp</Th>
          <Th numeric>Datensätze</Th>
          <Th numeric>Gültig</Th>
          <Th numeric>Fehlerhaft</Th>
          <Th numeric>In Dublettenpaaren</Th>
          <Th numeric>Referenzverletzungen</Th>
          <Th numeric>Blockierend</Th>
          <Th numeric>Warnungen</Th>
          <Th numeric>Vollständigkeit</Th>
        </>
      }
    >
      {entities.map((entity) => (
        <tr key={entity.entity_type}>
          <Td className="whitespace-nowrap">
            <Link href={`/datenqualitaet?objekttyp=${entity.entity_type}&lauf=${runId}`} className={TEXT_LINK}>
              {ENTITY_LABELS[entity.entity_type]}
            </Link>
          </Td>
          <Td numeric>{formatCount(entity.total_records)}</Td>
          <Td numeric>{formatCount(entity.valid_records)}</Td>
          <Td numeric>{formatCount(entity.invalid_records)}</Td>
          <Td numeric>{formatCount(entity.duplicate_candidates)}</Td>
          <Td numeric>{formatCount(entity.reference_violations)}</Td>
          <Td numeric>{formatCount(entity.blocking_issues)}</Td>
          <Td numeric>{formatCount(entity.warnings)}</Td>
          <Td numeric>
            {entity.completeness_percent === null ? "Keine Pflichtfelder" : formatPercent(entity.completeness_percent)}
          </Td>
        </tr>
      ))}
    </DataTable>
  );
}
