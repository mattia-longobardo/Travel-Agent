"use client";

import { useReducedMotion } from "framer-motion";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { AnalyticsDay } from "@/lib/types";
import { bucketDays, GRANULARITY_LABEL } from "@/lib/chartData";
import { AXIS_TICK, ChartDataTable, ChartTooltip, fmtInt, fmtUsd } from "@/components/admin/ChartParts";

export function AnalyticsCostChart({ data }: { data: AnalyticsDay[] }) {
  const reducedMotion = useReducedMotion();
  if (!data.length) return <p className="py-10 text-center text-sm text-muted-foreground">Nessun dato nel periodo.</p>;
  const buckets = bucketDays(data);
  const per = GRANULARITY_LABEL[buckets[0].granularity];
  const total = data.reduce((n, d) => n + d.estimated_cost_usd, 0);
  const partial = data.some((d) => d.has_unpriced) ? " (parziale)" : "";
  return (
    <figure className="flex flex-col gap-2">
      <div className="h-52 w-full" role="img"
        aria-label={`Costo stimato ${per}: totale ${fmtUsd(total)}${partial} nel periodo.`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={buckets} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="tick" tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: "var(--border)" }}
              interval="preserveStartEnd" minTickGap={16} />
            <YAxis width={54} tickFormatter={(v: number) => `$${v.toFixed(v < 0.01 ? 3 : 2)}`}
              tick={AXIS_TICK} tickLine={false} axisLine={false} />
            <Tooltip content={<ChartTooltip kind="cost" />} cursor={{ fill: "var(--muted)" }} />
            <Bar dataKey="estimated_cost_usd" name="Costo stimato" fill="var(--chart-1)" radius={[3, 3, 0, 0]}
              isAnimationActive={!reducedMotion} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ChartDataTable
        caption={`Costo stimato ${per}`}
        columns={["Periodo", "Costo (USD)", "Token", "Run"]}
        rows={buckets.map((b) => ({
          key: b.day,
          cells: [b.label, `${fmtUsd(b.estimated_cost_usd)}${b.has_unpriced ? " (parziale)" : ""}`, fmtInt(b.tokens), fmtInt(b.runs)],
        }))}
      />
    </figure>
  );
}
