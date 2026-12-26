"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  type TooltipContentProps,
  XAxis,
  YAxis,
} from "recharts";
import { formatCount, formatDateTime } from "@/lib/format";

interface TrendDatum {
  id: string;
  /** Axis label, unique per point. */
  label: string;
  finishedAt: string;
  value: number | null;
}

interface TrendChartProps {
  name: string;
  data: TrendDatum[];
  format: (value: number) => string;
  domain?: [number, number];
}

const AXIS_TEXT = { fontSize: 12, fill: "var(--color-ink-faint)" };

export function TrendChart({ name, data, format, domain }: TrendChartProps) {
  const labels = new Map(data.map((point) => [point.id, point.label]));
  const lastId = data.at(-1)?.id;
  return (
    <figure>
      <figcaption className="mb-2 font-medium">{name}</figcaption>
      <div className="h-44">
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 320, height: 176 }}>
          <LineChart data={data} margin={{ top: 24, right: 28, bottom: 0, left: 0 }} title={name}>
            <CartesianGrid vertical={false} stroke="var(--color-line)" />
            <XAxis
              dataKey="id"
              tickFormatter={(id: string) => labels.get(id) ?? ""}
              tick={AXIS_TEXT}
              tickLine={false}
              axisLine={{ stroke: "var(--color-line-strong)" }}
              padding={{ left: 24, right: 24 }}
              minTickGap={16}
            />
            <YAxis
              width={44}
              domain={domain ?? [0, "auto"]}
              tick={AXIS_TEXT}
              tickLine={false}
              axisLine={false}
              tickCount={5}
              allowDecimals={false}
              tickFormatter={(value: number) => formatCount(value)}
            />
            <Tooltip
              cursor={{ stroke: "var(--color-line-strong)" }}
              content={(props) => <TrendTooltip {...props} name={name} format={format} />}
              isAnimationActive={false}
            />
            <Line
              dataKey="value"
              name={name}
              stroke="var(--color-accent)"
              strokeWidth={2}
              isAnimationActive={false}
              dot={{ r: 4, fill: "var(--color-accent)", stroke: "var(--color-surface)", strokeWidth: 2 }}
              activeDot={{ r: 6, fill: "var(--color-accent)", stroke: "var(--color-surface)", strokeWidth: 2 }}
              label={({ x, y, value, index }) =>
                index !== undefined && data[index]?.id === lastId && typeof value === "number" ? (
                  <text
                    x={Number(x)}
                    y={Number(y) - 12}
                    textAnchor="middle"
                    fontSize={12}
                    fontWeight={600}
                    fill="var(--color-ink)"
                  >
                    {format(value)}
                  </text>
                ) : (
                  <g />
                )
              }
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function TrendTooltip({
  active,
  payload,
  name,
  format,
}: TooltipContentProps & Pick<TrendChartProps, "name" | "format">) {
  const point = payload[0]?.payload as TrendDatum | undefined;
  if (!active || !point || point.value === null) return null;
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 shadow-md">
      <p className="font-semibold">{format(point.value)}</p>
      <p className="text-xs text-ink-soft">{name}</p>
      <p className="text-xs text-ink-soft">
        {point.label}, {formatDateTime(point.finishedAt)}
      </p>
    </div>
  );
}
