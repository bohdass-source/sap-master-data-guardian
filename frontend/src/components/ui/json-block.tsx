import type { JsonObject } from "@/types/api";

export function JsonBlock({ value, label }: { value: JsonObject; label: string }) {
  if (Object.keys(value).length === 0) return <p className="text-ink-soft">Keine Parameter</p>;
  return (
    <pre
      tabIndex={0}
      aria-label={label}
      className="max-h-80 overflow-auto rounded-md bg-sunken p-3 font-mono text-xs"
    >
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}
