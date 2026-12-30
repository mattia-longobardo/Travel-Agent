"use client";
import { useMemo, useState } from "react";
import { useReducedMotion } from "framer-motion";
import { Download } from "lucide-react";
import { SplitFlap } from "@/components/SplitFlap";
import { PackageCard, formatDateRange } from "@/components/PackageCard";
import { LocationSelector } from "@/components/LocationSelector";
import { ResultBatchSelector } from "@/components/ResultBatchSelector";
import type { LocationGroup } from "@/lib/grouping";
import type { PackageCardData, ResultBatch } from "@/lib/types";

const STATE: Record<string, { label: string; tone: string }> = {
  best_value: { label: "Consigliata", tone: "text-go" },
  cheapest: { label: "Più economica", tone: "text-sign" },
  upgrade: { label: "Upgrade", tone: "text-board-muted" },
};

const ALL = "__all";

// "Creta (Heraklion) (HER)" → "Creta (Heraklion)": the code goes on its own split-flap field.
function placeName(p: PackageCardData): string {
  return (p.dest_name || p.destination || "").replace(/\s*\([A-Z]{3}\)\s*$/, "").trim();
}

// Board style: the IATA code on the flaps, the full name below it. Without a code, the name
// wraps instead of being cut to the width of the column.
function Destination({ p, flipKey }: { p: PackageCardData; flipKey: string }) {
  const name = placeName(p);
  if (!p.dest_iata) {
    return <span className="block break-words font-mono text-sm font-semibold uppercase leading-snug text-flap-text">{name}</span>;
  }
  return (
    <span className="flex min-w-0 flex-col items-start gap-1" title={name}>
      <SplitFlap key={flipKey} text={p.dest_iata} size={16} />
      <span className="block break-words text-xs text-board-muted">{name}</span>
    </span>
  );
}

function rowState(p: PackageCardData): { label: string; tone: string } | null {
  if (p.badge) return STATE[p.badge];
  if (p.kind === "separate") return { label: "Prezzo stimato", tone: "text-board-muted" };
  return null;
}

// `flipKey` changes with the tab and the result set: the code and price flaps remount and flip
// again. `index` staggers the rows (40ms each, at most 6 rows).
function BoardRow({ p, index, flipKey, open, onToggle }: {
  p: PackageCardData; index: number; flipKey: string; open: boolean; onToggle: () => void;
}) {
  const reduced = useReducedMotion();
  // The detail stays mounted while the row collapses, so its height can animate to 0.
  const [closing, setClosing] = useState(false);
  const [wasOpen, setWasOpen] = useState(open);
  if (wasOpen !== open) {
    setWasOpen(open);
    setClosing(!open && !reduced);
  }
  const state = rowState(p);
  const stars = p.hotel_stars ? `${p.hotel_stars}★` : "";
  const hotelMeta = [stars, p.hotel_rating ? String(p.hotel_rating).replace(".", ",") : ""].filter(Boolean).join(" · ");
  const dates = formatDateRange(p.date_from, p.date_to);
  const legs = p.departure_iata && p.dest_iata ? `${p.departure_iata} ${p.dest_iata}` : "";
  return (
    <li className={"border-t border-board-rule " + (open ? "bg-board-2 shadow-[inset_3px_0_0_var(--sign)]" : "")}
      style={{ "--row": Math.min(index, 5) } as React.CSSProperties}>
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="board-row grid w-full items-center gap-x-4 gap-y-2 px-4 py-3 text-left transition-colors hover:bg-board-2 sm:px-6"
      >
        <span className="min-w-0 [grid-area:dest]"><Destination p={p} flipKey={flipKey} /></span>
        <span className="min-w-0 [grid-area:hotel]">
          <span className="block truncate text-sm font-semibold text-white">{p.hotel_name || (p.kind === "flight_only" ? "Solo volo" : "Alloggio da confermare")}</span>
          {hotelMeta && <span className="block truncate text-xs text-board-muted">{hotelMeta}</span>}
        </span>
        <span className="board-dates hidden min-w-0 text-sm [grid-area:dates]">
          <span className="block font-semibold text-white">{dates}</span>
          <span className="block text-xs text-board-muted">{p.nights} notti</span>
        </span>
        <span className="flex min-w-0 items-center gap-2 [grid-area:leg] sm:flex-col sm:items-start sm:gap-1">
          {legs ? <SplitFlap text={legs} size={12} /> : null}
          {p.flight_summary && <span className="max-w-full truncate text-xs text-board-muted">{p.flight_summary}</span>}
        </span>
        <span className="justify-self-end [grid-area:price]">
          <SplitFlap key={flipKey} text={`${Math.round(p.price_per_person)}€`} cells={5} align="end" size={16} tone="sign" />
        </span>
        <span className="justify-self-end [grid-area:state] sm:justify-self-start">
          {state && (
            <span className={"inline-flex items-center gap-2 whitespace-nowrap text-sm font-semibold " + state.tone}>
              <span aria-hidden="true" className="size-[7px] rounded-full bg-current" />
              {state.label}
            </span>
          )}
        </span>
      </button>
      <div className="board-detail" data-open={open || undefined}
        onTransitionEnd={(e) => { if (e.target === e.currentTarget && !open) setClosing(false); }}>
        <div inert={!open}>
          {(open || closing) && (
            <div className="board-detail-body px-4 pb-5 pt-1 sm:px-6">
              <PackageCard data={p} />
            </div>
          )}
        </div>
      </div>
    </li>
  );
}

/**
 * The agent's results as a departures board: one fixed-width row per offer, the first
 * one opened with photo, reason and booking actions.
 */
export function DepartureBoard({
  title, packages, groups, selectedLocation, onSelectLocation,
  resultBatches, selectedResultBatchId, onSelectResultBatch, onExport,
}: {
  title: string;
  packages: PackageCardData[];
  groups: LocationGroup[];
  selectedLocation: string | null;
  onSelectLocation: (key: string) => void;
  resultBatches: ResultBatch[];
  selectedResultBatchId: string | null;
  onSelectResultBatch: (id: string) => void;
  onExport: () => void;
}) {
  const grouped = groups.length > 1;
  // Memoized: LocationSelector places its underline again when the tabs change.
  const tabs = useMemo(
    () => (grouped ? [{ key: ALL, label: "Tutte", items: packages }, ...groups] : []),
    [grouped, packages, groups],
  );
  const active = tabs.find((g) => g.key === selectedLocation) ?? tabs[0];
  const items = (active?.items ?? packages).slice(0, 10);
  // undefined = nothing chosen yet, so the first (best) offer opens; null = all closed.
  const [openId, setOpenId] = useState<string | null | undefined>(undefined);
  const openKey = openId === undefined || (openId !== null && !items.some((p) => p.id === openId))
    ? items[0]?.id ?? null
    : openId;
  const places = groups.length;
  const flipKey = `${selectedResultBatchId ?? ""}:${active?.key ?? ""}`;

  return (
    <section aria-label={title} className="@container overflow-hidden rounded-[4px] bg-board text-flap-text">
      <div className="flex flex-wrap items-end gap-4 px-4 pt-5 sm:px-6">
        <div className="min-w-0">
          <h2 className="text-xl font-bold text-white">{title}</h2>
          <p className="mt-0.5 text-sm text-board-muted">
            {packages.length} {packages.length === 1 ? "offerta" : "offerte"}
            {places > 1 ? ` su ${places} località` : ""} · ordinate per valore
          </p>
        </div>
        <ResultBatchSelector
          batches={resultBatches}
          selectedId={selectedResultBatchId}
          onSelect={onSelectResultBatch}
          className="ml-auto w-full sm:w-72"
        />
      </div>
      {grouped && active ? (
        <LocationSelector groups={tabs} selected={active.key} onSelect={onSelectLocation} className="mt-4 px-4 sm:px-6" />
      ) : (
        <div className="mt-4 border-b border-board-rule" />
      )}
      <div aria-hidden="true" className="board-row board-head hidden h-9 items-center gap-x-4 px-6 text-xs font-semibold text-board-muted">
        <span className="[grid-area:dest]">Destinazione</span>
        <span className="[grid-area:hotel]">Alloggio</span>
        <span className="board-dates hidden [grid-area:dates]">Date</span>
        <span className="[grid-area:leg]">Volo</span>
        <span className="justify-self-end [grid-area:price]">A persona</span>
        <span className="[grid-area:state]">Stato</span>
      </div>
      <ul>
        {items.map((p, i) => (
          <BoardRow key={p.id} p={p} index={i} flipKey={flipKey} open={p.id === openKey}
            onToggle={() => setOpenId(p.id === openKey ? null : p.id)} />
        ))}
      </ul>
      <div className="flex flex-col gap-2 border-t border-board-rule px-4 py-3 text-xs text-board-muted sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <span>Prezzi a persona. Il prezzo finale si conferma sul sito del fornitore</span>
        <button type="button" onClick={onExport}
          className="inline-flex items-center gap-1.5 self-start font-semibold text-flap-text hover:text-white">
          <Download aria-hidden="true" className="size-4" /> Esporta in Excel
        </button>
      </div>
    </section>
  );
}
