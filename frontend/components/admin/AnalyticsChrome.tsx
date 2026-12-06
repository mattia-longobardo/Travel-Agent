"use client";
import type { ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { SplitFlap } from "@/components/SplitFlap";
import { TravelMark } from "@/components/Brand";

/** Page width shared by the header and the content of every Analytics page. */
export const ANALYTICS_WIDTH = "mx-auto max-w-[105rem] px-3 sm:px-[clamp(1.5rem,3vw,3.5rem)]";

/** Black overhead sign of the Analytics pages: back, brand mark, title and one line of context. */
export function AnalyticsHeader({ title, subtitle, onBack }: { title: string; subtitle?: string; onBack: () => void }) {
  return (
    <header className="sticky top-0 z-20 bg-primary text-primary-foreground">
      <div className="mx-auto flex h-15 max-w-[105rem] items-center gap-3 px-2 sm:px-[clamp(1.5rem,3vw,3.5rem)]">
        <button type="button" aria-label="Indietro" onClick={onBack}
          className="grid size-10 shrink-0 place-items-center rounded-[3px] hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-sign">
          <ArrowLeft aria-hidden="true" className="size-5" />
        </button>
        <TravelMark />
        <h1 className="min-w-0 truncate text-lg font-bold">{title}</h1>
        {subtitle && <p className="hidden min-w-0 truncate text-sm text-[#b7bcc1] md:block">{subtitle}</p>}
      </div>
    </header>
  );
}

/** One field of the departures-board KPI strip. */
export function BoardKpi({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-2.5 text-left">
      <span className="text-sm font-semibold text-board-muted">{label}</span>
      <SplitFlap text={value.replace(/\s/g, "")} size={22} className="flex-wrap" />
      {sub && <span className="text-xs text-board-muted">{sub}</span>}
    </div>
  );
}

export function KpiBoard({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={"grid grid-cols-2 gap-x-4 gap-y-6 rounded-[4px] bg-board p-5 sm:p-6 " + className}>{children}</div>;
}

/** Segmented control in the signage style: the active option is the ink sign. */
export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string; options: { value: T; label: string }[]; value: T; onChange: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-[3px] border border-input bg-card p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}
          className={"h-8 min-w-11 rounded-[2px] px-3 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring "
            + (value === o.value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
