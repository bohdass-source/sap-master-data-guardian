/** Two arcs of an aurora: the application's own mark. */
function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className} fill="none" strokeWidth="2.5" strokeLinecap="round">
      <path d="M5 22.5c3.5-10 7.200-14 11-14s7.5 4 11 14" className="stroke-aurora" />
      <path d="M10.5 23.5c1.900-5.200 3.700-7.5 5.500-7.5s3.600 2.300 5.500 7.5" className="stroke-white" />
    </svg>
  );
}

export function Brand() {
  return (
    <span className="flex items-center gap-3">
      <BrandMark className="size-8 shrink-0" />
      <span className="leading-tight">
        <span className="block font-semibold text-white">Master Data Guardian</span>
        <span className="block text-xs text-shell-text">Nordlicht Energie Demo GmbH</span>
      </span>
    </span>
  );
}
