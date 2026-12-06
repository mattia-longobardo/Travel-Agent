"use client";

import { Building2, House, Hotel, Package, Plane } from "lucide-react";
import type { AccommodationType, SearchMode } from "@/lib/types";

const MODES: Array<{
  value: SearchMode;
  label: string;
  description: string;
  icon: typeof Plane;
}> = [
  { value: "hotel_only", label: "Solo hotel", description: "Alloggi senza volo", icon: Building2 },
  { value: "flight_only", label: "Solo volo", description: "Andata e ritorno", icon: Plane },
  { value: "flight_hotel", label: "Volo + hotel", description: "Confronta il viaggio completo", icon: Package },
];

const ACCOMMODATIONS: Array<{
  value: AccommodationType;
  label: string;
  description: string;
  icon: typeof Hotel;
}> = [
  { value: "hotel", label: "Hotel", description: "Hotel e resort", icon: Hotel },
  { value: "home", label: "Case", description: "Appartamenti e ville", icon: House },
  { value: "both", label: "Hotel e case", description: "Mostra entrambe", icon: Building2 },
];

export function TravelModeSelector({
  mode,
  accommodationType,
  onModeChange,
  onAccommodationTypeChange,
}: {
  mode: SearchMode;
  accommodationType: AccommodationType;
  onModeChange: (mode: SearchMode) => void;
  onAccommodationTypeChange: (type: AccommodationType) => void;
}) {
  return (
    <div className="flex w-full flex-col gap-4">
      <div>
        <p className="mb-2 text-left text-xs font-semibold text-muted-foreground">Cosa vuoi cercare?</p>
        <div
          role="tablist"
          aria-label="Tipo di ricerca"
          className="grid grid-cols-3 gap-1 rounded-[4px] border bg-card p-1"
        >
          {MODES.map(({ value, label, description, icon: Icon }) => {
            const active = mode === value;
            return (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onModeChange(value)}
                className={
                  "flex min-h-18 min-w-0 flex-col items-center justify-center gap-1 rounded-[3px] px-2 py-2 text-center transition-colors " +
                  (active
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground")
                }
              >
                <Icon aria-hidden="true" className="size-5 shrink-0" />
                <span className="text-xs font-semibold sm:text-sm">{label}</span>
                <span className="hidden text-[11px] leading-tight opacity-75 sm:block">
                  {description}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {mode !== "flight_only" && (
        <fieldset className="text-left">
          <legend className="mb-2 text-xs font-semibold text-muted-foreground">Tipo di alloggio</legend>
          <div role="radiogroup" aria-label="Tipo di alloggio" className="grid grid-cols-3 gap-2">
            {ACCOMMODATIONS.map(({ value, label, description, icon: Icon }) => {
              const active = accommodationType === value;
              return (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => onAccommodationTypeChange(value)}
                  className={
                    "flex min-h-16 min-w-0 flex-col items-center justify-center gap-1 rounded-[3px] border bg-card px-2 py-2 text-center transition-colors " +
                    (active
                      ? "border-foreground text-foreground shadow-[inset_0_0_0_1px_var(--foreground)]"
                      : "border-border text-muted-foreground hover:border-foreground/50")
                  }
                >
                  <Icon aria-hidden="true" className="size-4" />
                  <span className="text-xs font-semibold sm:text-sm">{label}</span>
                  <span className="hidden text-[11px] leading-tight text-muted-foreground sm:block">
                    {description}
                  </span>
                </button>
              );
            })}
          </div>
        </fieldset>
      )}
    </div>
  );
}
