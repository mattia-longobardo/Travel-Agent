"use client";
import type { AnalyticsPath } from "@/lib/types";
import { AnalyticsPathGraph } from "@/components/AnalyticsPathGraph";

const MAX_PATHS = 12;

export function AnalyticsPathChart({ paths }: { paths: AnalyticsPath[] }) {
  if (!paths.length) return <p className="py-10 text-center text-sm text-muted-foreground">Nessun percorso.</p>;
  const hidden = paths.slice(MAX_PATHS);
  const hiddenRuns = hidden.reduce((n, p) => n + p.count, 0);
  return (
    <div className="flex flex-col gap-3">
      <AnalyticsPathGraph paths={paths.slice(0, MAX_PATHS)} />
      {hidden.length > 0 && (
        <p className="text-xs text-muted-foreground">
          +{hidden.length} altri {hidden.length === 1 ? "percorso" : "percorsi"} ({hiddenRuns.toLocaleString("it-IT")} run)
        </p>
      )}
    </div>
  );
}
