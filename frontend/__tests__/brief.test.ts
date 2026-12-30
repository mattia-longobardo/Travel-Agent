import { briefSummary } from "@/lib/brief";
import type { BriefData } from "@/lib/types";

const brief: BriefData = {
  destination_hint: "mare", date_from: "2026-08-16", date_to: "2026-08-23",
  window_from: null, window_to: null, trip_nights: null, dates_flexible: false,
  adults: 2, children_ages: [], budget_per_person: 800, currency: "EUR",
  min_stars: 4, origin_iata: ["MXP", "LIN"],
};

test("summarises the brief for the header", () => {
  expect(briefSummary(brief)).toEqual(["MXP/LIN → mare", "16 ago – 23 ago", "2 adulti", "max 800 € a testa", "hotel 4★ o più"]);
});

test("skips a non-numeric budget and an empty brief", () => {
  expect(briefSummary({ ...brief, budget_per_person: "tanto" as unknown as number }).join()).not.toMatch(/NaN|tanto/);
  expect(briefSummary(null)).toEqual([]);
});

test("shows a minimum budget without a ceiling", () => {
  const out = briefSummary({ ...brief, budget_per_person: null, budget_min_per_person: 1500 }).join(" | ");
  expect(out).toMatch(/da 1\.?500 € a testa/);
  expect(out).not.toContain("max");
});

test("a stay-only brief shows no departure airports", () => {
  // Chat 53: the header read "LIN/MXP/BGY → La Thuile in Italia" for a stay-only search.
  const out = briefSummary({ ...brief, destination_hint: "La Thuile", search_mode: "hotel_only" });
  expect(out[0]).toBe("La Thuile");
});
