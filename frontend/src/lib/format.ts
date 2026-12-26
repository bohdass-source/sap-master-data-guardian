import type { IsoDate, IsoDateTime } from "@/types/api";

const LOCALE = "de-DE";
const TIME_ZONE = "Europe/Berlin";

const EMPTY = "–";

const integer = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const flexible = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2 });
const dateFormat = new Intl.DateTimeFormat(LOCALE, {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  timeZone: TIME_ZONE,
});
const dateTimeFormat = new Intl.DateTimeFormat(LOCALE, {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TIME_ZONE,
});

export function formatCount(value: number | null | undefined): string {
  return value === null || value === undefined ? EMPTY : integer.format(value);
}

/** One decimal place, used for scores and similarities from 0 to 100. */
export function formatScore(value: number | null | undefined): string {
  return value === null || value === undefined ? EMPTY : decimal.format(value);
}

export function formatPercent(value: number | null | undefined): string {
  return value === null || value === undefined ? EMPTY : `${decimal.format(value)} %`;
}

export function formatNumber(value: number): string {
  return flexible.format(value);
}

/** Date-only values are calendar dates and must not shift with the time zone. */
export function formatDate(value: IsoDate | IsoDateTime | null | undefined): string {
  if (!value) return EMPTY;
  const plain = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return plain ? `${plain[3]}.${plain[2]}.${plain[1]}` : dateFormat.format(new Date(value));
}

export function formatDateTime(value: IsoDateTime | null | undefined): string {
  return value ? `${dateTimeFormat.format(new Date(value)).replace(",", "")} Uhr` : EMPTY;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${integer.format(bytes)} Byte`;
  if (bytes < 1024 * 1024) return `${decimal.format(bytes / 1024)} KB`;
  return `${decimal.format(bytes / (1024 * 1024))} MB`;
}

export function formatDuration(milliseconds: number): string {
  return milliseconds < 1000
    ? `${integer.format(milliseconds)} ms`
    : `${decimal.format(milliseconds / 1000)} s`;
}

/** "1 Befund", "12 Befunde" */
export function countLabel(value: number, singular: string, plural: string): string {
  return `${formatCount(value)} ${value === 1 ? singular : plural}`;
}
