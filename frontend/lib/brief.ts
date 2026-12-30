import type { BriefData } from "@/lib/types";

function shortDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("it-IT", { day: "numeric", month: "short" });
}

/** The trip brief as short parts for the header line, e.g. "MXP → Canarie", "12 feb – 19 feb". */
export function briefSummary(brief: BriefData | null): string[] {
  if (!brief) return [];
  const out: string[] = [];
  // A stay-only trip has no departure: the user travels on their own.
  const origin = brief.search_mode !== "hotel_only" && brief.origin_iata?.length ? brief.origin_iata.join("/") : "";
  const dest = brief.destination_hint?.trim() || "";
  if (origin || dest) out.push([origin, dest || "destinazione da definire"].filter(Boolean).join(" → "));
  if (brief.dates_flexible && brief.window_from) {
    out.push(`tra ${shortDate(brief.window_from)} e ${shortDate(brief.window_to ?? brief.window_from)}`);
  } else if (brief.date_from) {
    out.push(brief.date_to ? `${shortDate(brief.date_from)} – ${shortDate(brief.date_to)}` : shortDate(brief.date_from));
  }
  if (brief.trip_nights) out.push(`${brief.trip_nights} notti`);
  if (brief.adults) {
    const kids = brief.children_ages?.length ? ` + ${brief.children_ages.length} bambini` : "";
    out.push(`${brief.adults} ${brief.adults === 1 ? "adulto" : "adulti"}${kids}`);
  }
  // Only a numeric budget: a malformed value is skipped instead of showing "NaN EUR".
  const budget = Number(brief.budget_per_person);
  if (brief.budget_per_person && Number.isFinite(budget)) {
    out.push(`max ${Math.round(budget).toLocaleString("it-IT")} ${brief.currency === "EUR" ? "€" : brief.currency} a testa`);
  } else if (brief.budget_min_per_person && Number.isFinite(Number(brief.budget_min_per_person))) {
    out.push(`da ${Math.round(Number(brief.budget_min_per_person)).toLocaleString("it-IT")} ${brief.currency === "EUR" ? "€" : brief.currency} a testa`);
  }
  if (brief.search_mode !== "flight_only" && brief.min_stars) out.push(`hotel ${brief.min_stars}★ o più`);
  return out;
}
