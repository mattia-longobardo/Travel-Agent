import type { PackageCardData } from "@/lib/types";

export const XLSX_HEADERS = [
  "Destinazione",
  "Partenza",
  "Prezzo/persona",
  "Prezzo totale",
  "Valuta",
  "Notti",
  "Dal",
  "Al",
  "Hotel",
  "Stelle",
  "Rating",
  "Volo",
  "Avvisi",
  "Link",
] as const;

/** Human-readable location label for a card. */
function locationOf(p: PackageCardData): string {
  return p.dest_name ?? p.destination ?? "";
}

/** Grouping key for "distinct location" detection: prefer the IATA code, fall back to the label. */
function locationKey(p: PackageCardData): string {
  return p.dest_iata ?? locationOf(p);
}

function rowFor(p: PackageCardData): Record<(typeof XLSX_HEADERS)[number], string | number> {
  return {
    Destinazione: p.destination ?? "",
    Partenza: p.departure_iata ?? "",
    "Prezzo/persona": Math.round(p.price_per_person),
    "Prezzo totale": Math.round(p.price_total),
    Valuta: p.currency ?? "",
    Notti: p.nights ?? 0,
    Dal: p.date_from ?? "",
    Al: p.date_to ?? "",
    Hotel: p.hotel_name ?? "",
    Stelle: p.hotel_stars ?? "",
    Rating: p.hotel_rating ?? "",
    Volo: p.flight_summary ?? "",
    Avvisi: (p.unmet ?? []).join(" · "),
    // The click-time checkout link is relative: make it usable outside the app.
    Link: p.booking_url?.startsWith("/") && typeof window !== "undefined"
      ? `${window.location.origin}${p.booking_url}` : p.booking_url ?? "",
  };
}

/**
 * Header row + one row per card. When the rows span more than one distinct location, a
 * "Località" column comes first so the workbook stays self-explanatory.
 */
export function packagesSheet(rows: PackageCardData[]): (string | number)[][] {
  const multiLocation = new Set(rows.map(locationKey)).size > 1;
  const header = multiLocation ? ["Località", ...XLSX_HEADERS] : [...XLSX_HEADERS];
  const data = rows.map((p) => {
    const row = rowFor(p);
    const cells = XLSX_HEADERS.map((h) => row[h]);
    return multiLocation ? [locationOf(p), ...cells] : cells;
  });
  return [header, ...data];
}

/**
 * Build and download an .xlsx workbook from the current results array.
 * Client-side only (Contract C3): no backend endpoint involved.
 */
export async function exportPackagesXlsx(title: string, rows: PackageCardData[]): Promise<void> {
  // Loaded on demand: the writer is only needed when the user exports.
  const { default: writeExcelFile } = await import("write-excel-file/browser");
  const safe = (title || "viaggio").replace(/[\\/:*?"<>|]+/g, "_");
  await writeExcelFile(packagesSheet(rows), { sheet: "Pacchetti" }).toFile(`${safe}.xlsx`);
}
