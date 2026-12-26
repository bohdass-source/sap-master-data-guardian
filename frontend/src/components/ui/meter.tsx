import { cn } from "@/lib/cn";

interface MeterProps {
  /** 0 to 100 */
  value: number;
  className?: string;
  barClassName?: string;
}

/** Decorative bar; the value is always printed next to it. */
export function Meter({ value, className, barClassName = "bg-accent" }: MeterProps) {
  const width = Math.min(100, Math.max(0, value));
  return (
    <div aria-hidden className={cn("h-2 w-full overflow-hidden rounded-full bg-sunken", className)}>
      <div className={cn("h-full rounded-r", barClassName)} style={{ width: `${width}%` }} />
    </div>
  );
}
