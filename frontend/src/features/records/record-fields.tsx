"use client";

import { DataTable, Td, Th } from "@/components/ui/table";
import { useCatalog } from "@/features/datasets/queries";
import { cn } from "@/lib/cn";
import { formatCount, formatDate } from "@/lib/format";
import type { CatalogField, EntityType, MasterRecord } from "@/types/api";

const CODE_LABELS: Record<string, string> = {
  STROM: "Strom",
  GAS: "Gas",
  PERSON: "Person",
  ORGANIZATION: "Organisation",
  MALO: "Marktlokation",
  MELO: "Messlokation",
};

/** Value of a master data field in German notation. Null stands for an empty field. */
export function formatFieldValue(field: CatalogField, value: string | number | null | undefined): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (field.type === "date") return formatDate(String(value));
  if (field.type === "enum") return CODE_LABELS[value] ?? String(value);
  return typeof value === "number" ? formatCount(value) : value;
}

export function FieldValue({ field, value }: { field: CatalogField; value: string | number | null | undefined }) {
  const text = formatFieldValue(field, value);
  if (text === null) return <span className="text-ink-faint">Leer</span>;
  return <span className={field.is_key || field.reference ? "font-mono" : undefined}>{text}</span>;
}

interface RecordFieldsProps {
  entityType: EntityType;
  record: MasterRecord;
  highlight?: string | null;
}

export function RecordFields({ entityType, record, highlight }: RecordFieldsProps) {
  const fields = useCatalog().data?.find((entity) => entity.type === entityType)?.fields ?? [];
  return (
    <DataTable
      label="Felder des Datensatzes"
      head={
        <>
          <Th className="w-2/5">Feld</Th>
          <Th>Wert</Th>
        </>
      }
    >
      {fields.map((field) => {
        const marked = field.name === highlight;
        return (
          <tr key={field.name} className={cn(marked && "bg-medium-soft")}>
            <Td>
              {field.label}
              {marked && <span className="ml-2 text-xs font-medium text-medium">Betroffen</span>}
            </Td>
            <Td>
              <FieldValue field={field} value={record[field.name]} />
            </Td>
          </tr>
        );
      })}
    </DataTable>
  );
}
