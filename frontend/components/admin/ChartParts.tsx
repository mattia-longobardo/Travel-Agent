"use client";
import type { ReactNode } from "react";
import type { ChartBucket } from "@/lib/chartData";

export const fmtInt = (n: number) => (n ?? 0).toLocaleString("it-IT");
export const fmtUsd = (value: number) => `$${value.toFixed(value < 0.01 ? 6 : 2)}`;
export const pct = (ok: number, err: number) => (ok + err ? `${((ok / (ok + err)) * 100).toFixed(1)}%` : "—");

/** Shared axis/grid styling from the design tokens. */
export const AXIS_TICK = { fill: "var(--muted-foreground)", fontSize: 11 };

export const OUTCOME_SERIES = [
  { key: "successes", name: "Riusciti", color: "var(--chart-success)" },
  { key: "errors", name: "Errori tecnici", color: "var(--chart-error)" },
  { key: "cancelled", name: "Annullati", color: "var(--chart-cancelled)" },
] as const;

/** One tooltip for every analytics chart: themed, it-IT date, period totals. */
export function ChartTooltip({ active, payload, kind }: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: ChartBucket }>;
  kind: "outcome" | "cost";
}) {
  const row = payload?.[0]?.payload;
  if (!active || !row) return null;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <p className="mb-1 font-medium">{row.label}</p>
      {kind === "outcome" ? (
        <>
          {OUTCOME_SERIES.map((s) => (
            <p key={s.key} className="flex items-center gap-2">
              <span aria-hidden className="size-2 rounded-sm" style={{ backgroundColor: s.color }} />
              {s.name}: {fmtInt(row[s.key])}
            </p>
          ))}
          <p className="mt-1 border-t pt-1">Run: {fmtInt(row.runs)} · successo {pct(row.successes, row.errors)}</p>
        </>
      ) : (
        <>
          <p>Costo: {fmtUsd(row.estimated_cost_usd)}{row.has_unpriced ? " (parziale)" : ""}</p>
          <p>Token: {fmtInt(row.tokens)}</p>
          <p>Run: {fmtInt(row.runs)}</p>
        </>
      )}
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

/** Column headers of the Analytics tables: sentence case, like the departures board head. */
export const TABLE_HEAD = "border-b text-left text-xs font-semibold text-muted-foreground";

/** Text tones of a run outcome; each is >= 4.5:1 on the white card. */
export const OUTCOME_TONE = {
  success: "text-go-ink",
  error: "text-destructive",
  cancelled: "text-muted-foreground",
  none: "text-muted-foreground",
} as const;

/** Status as colored text with a dot, as in the "Stato" column of the departures board. */
export function StatusText({ tone, children }: { tone: keyof typeof OUTCOME_TONE; children: ReactNode }) {
  return (
    <span className={"inline-flex items-center gap-2 whitespace-nowrap text-sm font-semibold " + OUTCOME_TONE[tone]}>
      <span aria-hidden="true" className="size-[7px] shrink-0 rounded-full bg-current" />
      {children}
    </span>
  );
}
