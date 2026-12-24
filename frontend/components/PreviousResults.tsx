"use client";
import type { ReactNode } from "react";
import { ChevronDown, History } from "lucide-react";

// Results that answer an earlier request: folded into one bar, dimmed when opened, so they
// never read as the answer to the newest message.
export function PreviousResults({ stale, count, children }: {
  stale: boolean;
  count: number;
  children: ReactNode;
}) {
  if (!stale) return <>{children}</>;
  return (
    <details data-testid="previous-results" className="group rounded-[4px] border border-dashed border-border">
      <summary className="flex cursor-pointer list-none items-center gap-2.5 px-4 py-3 text-sm [&::-webkit-details-marker]:hidden">
        <History aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
        <span className="rounded-[3px] bg-muted px-1.5 py-0.5 text-xs font-bold text-muted-foreground">Precedenti</span>
        <span className="min-w-0 flex-1 text-muted-foreground">
          {count} {count === 1 ? "opzione" : "opzioni"} della ricerca prima della tua ultima richiesta
        </span>
        <span className="shrink-0 font-semibold group-open:hidden">Mostra</span>
        <span className="hidden shrink-0 font-semibold group-open:inline">Nascondi</span>
        <ChevronDown aria-hidden="true" className="size-4 shrink-0 motion-safe:transition-transform group-open:rotate-180" />
      </summary>
      <div className="px-2 pb-2 opacity-60 grayscale-[40%]">{children}</div>
    </details>
  );
}
