import { vi } from "vitest";
import writeExcelFile from "write-excel-file/browser";
import { exportPackagesXlsx, packagesSheet, XLSX_HEADERS } from "@/lib/excel";
import type { PackageCardData } from "@/lib/types";

// The real writer opens a "Save as" download: stub it and keep the sheet data it receives.
const toFile = vi.fn(async () => {});
vi.mock("write-excel-file/browser", () => ({ default: vi.fn(() => ({ toFile })) }));

/** Rows as header-keyed records, like the old xlsx `sheet_to_json`. */
function records(sheet: (string | number)[][]): Record<string, unknown>[] {
  const [header, ...rows] = sheet;
  return rows.map((r) => Object.fromEntries(header.map((h, i) => [h, r[i]])));
}

const card: PackageCardData = {
  id: "pkg-1",
  kind: "package",
  badge: "best_value",
  destination: "Tenerife (TFS)",
  departure_iata: "MXP",
  price_per_person: 690,
  price_total: 1380,
  currency: "EUR",
  nights: 7,
  date_from: "2026-08-18",
  date_to: "2026-08-25",
  hotel_name: "Hotel Sol",
  hotel_stars: 4,
  hotel_rating: 8.6,
  flight_summary: "MXP → TFS",
  unmet: ["Supera il budget di 120€ a persona"],
  booking_url: "https://book.example/offer/1",
};

test("writes the 'Pacchetti' sheet to a file named after the sanitized title", async () => {
  await exportPackagesXlsx("La mia/ricerca", [card]);

  expect(toFile).toHaveBeenCalledWith("La mia_ricerca.xlsx");
  const [sheet, options] = vi.mocked(writeExcelFile).mock.calls.at(-1)!;
  expect(options).toEqual({ sheet: "Pacchetti" });
  expect(sheet).toEqual(packagesSheet([card]));
});

test("builds a sheet with the expected headers and values", () => {
  const sheet = packagesSheet([card]);
  for (const h of XLSX_HEADERS) expect(sheet[0]).toContain(h);

  const [row] = records(sheet);
  expect(row.Link).toBe("https://book.example/offer/1");
  expect(row.Partenza).toBe("MXP");
  expect(row.Avvisi).toBe("Supera il budget di 120€ a persona");
  expect(row["Prezzo/persona"]).toBe(690);
});

test("single location: no 'Località' column (headers identical to today)", () => {
  const second: PackageCardData = { ...card, id: "pkg-2", badge: "cheapest", hotel_name: "Hotel Luna" };
  const sheet = packagesSheet([card, second]);

  expect(sheet[0]).not.toContain("Località");
  expect(sheet[0]).toEqual([...XLSX_HEADERS]);
});

test("multiple locations: adds a 'Località' column with per-row values", () => {
  const tenerife: PackageCardData = {
    ...card, id: "pkg-tfs", dest_iata: "TFS", dest_name: "Tenerife", destination: "Tenerife (TFS)",
  };
  const crete: PackageCardData = {
    ...card, id: "pkg-her", dest_iata: "HER", dest_name: "Creta", destination: "Creta (HER)",
  };
  const sheet = packagesSheet([tenerife, crete]);

  expect(sheet[0][0]).toBe("Località");
  for (const h of XLSX_HEADERS) expect(sheet[0]).toContain(h);
  const rows = records(sheet);
  expect(rows[0]["Località"]).toBe("Tenerife");
  expect(rows[1]["Località"]).toBe("Creta");
});

test("multiple locations distinguished by dest_iata fall back to destination for the label", () => {
  const a: PackageCardData = { ...card, id: "a", dest_iata: "TFS", destination: "Tenerife (TFS)" };
  const b: PackageCardData = { ...card, id: "b", dest_iata: "HER", destination: "Creta (HER)" };
  const rows = records(packagesSheet([a, b]));

  expect(rows[0]["Località"]).toBe("Tenerife (TFS)");
  expect(rows[1]["Località"]).toBe("Creta (HER)");
});
