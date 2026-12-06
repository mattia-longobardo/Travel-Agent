"use client";
import type { AnalyticsPath } from "@/lib/types";

// Fixed color per LangGraph node, so a node keeps its color in every row. The color is only on
// the dot and border; the text stays in --foreground for contrast.
const PALETTE = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)"];
const NODE_COLORS: Record<string, string> = {
  intake: "var(--chart-3)",
  scout: "var(--chart-5)",
  flight: "var(--chart-1)",
  hotel: "var(--chart-2)",
  package: "var(--chart-4)",
  optimizer: "var(--foreground)",
  presenter: "var(--muted-foreground)",
};

export function nodeColor(node: string): string {
  if (NODE_COLORS[node]) return NODE_COLORS[node];
  let h = 0;
  for (const ch of node) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length];
}

/** Renders an agent node-path as a row of chips joined by arrows. */
export function PathChips({ path }: { path: string[] }) {
  if (!path.length) {
    return <span className="text-sm text-muted-foreground">—</span>;
  }
  return (
    <span className="flex flex-wrap items-center gap-1">
      {path.map((node, i) => (
        <span key={`${node}-${i}`} className="flex items-center gap-1">
          {i > 0 && <span aria-hidden className="text-muted-foreground">→</span>}
          <span
            data-node-color={nodeColor(node)}
            className="flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium text-foreground"
            style={{ borderColor: nodeColor(node), backgroundColor: `color-mix(in oklch, ${nodeColor(node)} 10%, transparent)` }}
          >
            <span aria-hidden className="size-1.5 rounded-full" style={{ backgroundColor: nodeColor(node) }} />
            {node}
          </span>
        </span>
      ))}
    </span>
  );
}

function fmtMs(ms: number): string {
  if (!ms) return "0 ms";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)} ms`;
}

export function AnalyticsPathGraph({ paths }: { paths: AnalyticsPath[] }) {
  const sorted = [...paths].sort((a, b) => b.count - a.count);
  const max = sorted.reduce((m, p) => Math.max(m, p.count), 0) || 1;

  if (!sorted.length) {
    return <p className="text-sm text-muted-foreground">Nessun percorso registrato.</p>;
  }

  return (
    <div className="flex flex-col gap-3">
      {sorted.map((p, idx) => {
        const pct = Math.max(4, Math.round((p.count / max) * 100));
        return (
          <div key={idx} className="flex flex-col gap-1.5" data-testid="path-row">
            <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
              <PathChips path={p.path} />
              <div className="shrink-0 text-xs text-muted-foreground sm:text-right">
                <span className="font-semibold text-foreground">{p.count}</span> run · {fmtMs(p.avg_latency_ms)} · {Math.round(p.avg_tokens)} tok
              </div>
            </div>
            <div className="h-2 w-full overflow-hidden rounded bg-muted">
              <div className="h-2 rounded bg-primary" style={{ width: `${pct}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}
