import { AlertTriangle } from "lucide-react";
import type { PackageCardData } from "@/lib/types";

// True when there are results and none is within the budget per person of the brief.
export function noneWithinBudget(packages: PackageCardData[]): boolean {
  return packages.length > 0 && packages.every((p) => p.over_budget === true);
}

// Wayfinding sign: yellow panel, black pictogram tile, as the "Segnaletica" signs of the board.
export function OverBudgetBanner() {
  return (
    <div role="status" className="flex items-stretch overflow-hidden rounded-[3px] bg-sign text-primary">
      <span className="grid w-12 shrink-0 place-items-center bg-primary text-sign">
        <AlertTriangle aria-hidden="true" className="size-5" />
      </span>
      <p className="px-4 py-3 text-sm leading-snug sm:text-[15px]">
        <b className="font-bold">Nessuna opzione entro il tuo budget.</b>{" "}
        Ecco le migliori che ho trovato: il prezzo a persona è sopra la cifra indicata.
      </p>
    </div>
  );
}
