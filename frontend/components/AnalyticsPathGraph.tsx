"use client";
import type { AnalyticsPath } from "@/lib/types";

// Fixed marker color per LangGraph node, so a node keeps its color in every row. Red and green
// are left out: on these pages they mean error and success. The color is only on the marker;
// the node name stays in --foreground for contrast.
const PALETTE = ["#121416", "#8a6d00", "#2f6690", "#7a4f8a", "#7d848b", "#a33a73"];
const NODE_COLORS: Record<string, string> = {
  intake: "#7d848b",
  scout: "#8a6d00",
  flight: "#121416",
  hotel: "#2f6690",
  package: "#7a4f8a",
  optimizer: "var(--sign)",
  presenter: "#a33a73",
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
          {i > 0 && <span aria-hidden className="text-muted-foreground">›</span>}
          <span
            data-node-color={nodeColor(node)}
            className="flex items-center gap-1.5 rounded-[3px] border border-border bg-card px-1.5 py-0.5 font-mono text-xs font-semibold text-foreground"
          >
            <span aria-hidden className="size-2 rounded-[1px] ring-1 ring-foreground/25" style={{ backgroundColor: nodeColor(node) }} />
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
    <ol className="flex flex-col">
      {sorted.map((p, idx) => {
        const pct = Math.max(4, Math.round((p.count / max) * 100));
        return (
          <li key={idx} className="flex flex-col gap-2 border-t py-3 first:border-t-0 first:pt-0" data-testid="path-row">
            <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
              <PathChips path={p.path} />
              <div className="shrink-0 text-xs text-muted-foreground tabular-nums sm:text-right">
                <span className="text-sm font-bold text-foreground">{p.count}</span> run · {fmtMs(p.avg_latency_ms)} · {Math.round(p.avg_tokens)} tok
              </div>
            </div>
            <div aria-hidden className="h-1 w-full bg-muted">
              <div className="h-1 bg-foreground" style={{ width: `${pct}%` }} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}
