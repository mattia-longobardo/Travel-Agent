"use client";
import type { ChartBucket } from "@/lib/chartData";

export const fmtInt = (n: number) => (n ?? 0).toLocaleString("it-IT");
export const fmtUsd = (value: number) => `$${value.toFixed(value < 0.01 ? 6 : 2)}`;

/** Shared axis/grid styling from the design tokens. */
export const AXIS_TICK = { fill: "var(--muted-foreground)", fontSize: 11 };

/** Tooltip of the cost chart: themed, it-IT date, period totals. */
export function ChartTooltip({ active, payload }: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: ChartBucket }>;
}) {
  const row = payload?.[0]?.payload;
  if (!active || !row) return null;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <p className="mb-1 font-medium">{row.label}</p>
      <p>Costo: {fmtUsd(row.estimated_cost_usd)}{row.has_unpriced ? " (parziale)" : ""}</p>
      <p>Token: {fmtInt(row.tokens)}</p>
      <p>Run: {fmtInt(row.runs)}</p>
    </div>
  );
}

/** Screen-reader alternative to the chart: the same buckets as a table. */
export function ChartDataTable({ caption, columns, rows }: {
  caption: string;
  columns: string[];
  rows: { key: string; cells: (string | number)[] }[];
}) {
  return (
    <table className="sr-only">
      <caption>{caption}</caption>
      <thead><tr>{columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>{r.cells.map((c, i) => (i === 0 ? <th key={i} scope="row">{c}</th> : <td key={i}>{c}</td>))}</tr>
        ))}
      </tbody>
    </table>
  );
}

/** Column headers of the admin tables: sentence case, like the departures board head. */
export const TABLE_HEAD = "border-b text-left text-xs font-semibold text-muted-foreground";
