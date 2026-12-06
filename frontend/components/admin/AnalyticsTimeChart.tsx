"use client";
import { useReducedMotion } from "framer-motion";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import type { AnalyticsDay } from "@/lib/types";
import { bucketDays, GRANULARITY_LABEL } from "@/lib/chartData";
import { AXIS_TICK, ChartDataTable, ChartTooltip, OUTCOME_SERIES, fmtInt, pct } from "@/components/admin/ChartParts";

export function AnalyticsTimeChart({ data }: { data: AnalyticsDay[] }) {
  const reducedMotion = useReducedMotion();
  if (!data.length) return <p className="py-10 text-center text-sm text-muted-foreground">Nessun dato nel periodo.</p>;
  const buckets = bucketDays(data);
  const per = GRANULARITY_LABEL[buckets[0].granularity];
  const totals = Object.fromEntries(OUTCOME_SERIES.map((s) => [s.key, data.reduce((n, d) => n + d[s.key], 0)]));
  const summary = `Esiti dei run ${per}: ${OUTCOME_SERIES.map((s) => `${fmtInt(totals[s.key])} ${s.name.toLowerCase()}`).join(", ")}; successo ${pct(totals.successes, totals.errors)}.`;
  return (
    <figure className="flex flex-col gap-2">
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {OUTCOME_SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span aria-hidden className="size-2.5 rounded-sm" style={{ backgroundColor: s.color }} />
            {s.name} <span className="font-medium text-foreground">{fmtInt(totals[s.key])}</span>
          </li>
        ))}
      </ul>
      <div className="h-64 w-full" role="img" aria-label={summary}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={buckets} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="tick" tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: "var(--border)" }}
              interval="preserveStartEnd" minTickGap={16} />
            <YAxis allowDecimals={false} tick={AXIS_TICK} tickLine={false} axisLine={false} width={32} />
            <Tooltip content={<ChartTooltip kind="outcome" />} cursor={{ fill: "var(--muted)" }} />
            {OUTCOME_SERIES.map((s, i) => (
              <Bar key={s.key} stackId="outcome" dataKey={s.key} name={s.name} fill={s.color}
                // 1px separator between stacked segments
                stroke="var(--background)" strokeWidth={1}
                radius={i === OUTCOME_SERIES.length - 1 ? [3, 3, 0, 0] : undefined}
                isAnimationActive={!reducedMotion} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ChartDataTable
        caption={`Esiti dei run ${per}`}
        columns={["Periodo", ...OUTCOME_SERIES.map((s) => s.name), "Successo"]}
        rows={buckets.map((b) => ({ key: b.day, cells: [b.label, b.successes, b.errors, b.cancelled, pct(b.successes, b.errors)] }))}
      />
    </figure>
  );
}
