import { fireEvent, render, screen, within } from "@testing-library/react";
import { DepartureBoard } from "@/components/DepartureBoard";
import { groupByLocation } from "@/lib/grouping";
import type { PackageCardData } from "@/lib/types";

const offer = (id: string, destination: string, price: number, badge: PackageCardData["badge"] = null): PackageCardData => ({
  id, kind: "package", badge, destination, dest_iata: destination.slice(-4, -1), price_per_person: price,
  price_total: price * 2, currency: "EUR", nights: 7, hotel_name: `Hotel ${id}`,
  booking_url: "https://www.lastminute.com/checkout",
});

function renderBoard(packages: PackageCardData[]) {
  const groups = groupByLocation(packages);
  return render(
    <DepartureBoard title="Partenze" packages={packages} groups={groups} selectedLocation={groups[0].key}
      onSelectLocation={() => {}} resultBatches={[]} selectedResultBatchId={null}
      onSelectResultBatch={() => {}} onExport={() => {}} />,
  );
}

test("opens the first offer and toggles another row", () => {
  renderBoard([offer("a", "Tenerife (TFS)", 742, "best_value"), offer("b", "Tenerife (TFS)", 694)]);
  expect(screen.getByText("Consigliata")).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: /vai all'offerta/i })).toHaveLength(1);
  const rows = screen.getAllByRole("button", { expanded: false });
  fireEvent.click(rows[0]);
  expect(screen.getAllByRole("button", { expanded: true })).toHaveLength(1);
});

test("price field is a fixed-width split-flap with an accessible label", () => {
  renderBoard([offer("a", "Tenerife (TFS)", 742)]);
  expect(screen.getByLabelText("742€")).toBeInTheDocument();
});

test("destination shows the IATA code with the full name readable", () => {
  renderBoard([{ ...offer("a", "Palma di Maiorca, Spagna (PMI)", 585), dest_iata: "PMI" }]);
  expect(screen.getByLabelText("PMI")).toBeInTheDocument();
  expect(screen.getByText("Palma di Maiorca, Spagna")).toBeInTheDocument();
  expect(screen.getByTitle("Palma di Maiorca, Spagna")).toBeInTheDocument();
});

test("without a code the full destination name is shown, not cut", () => {
  renderBoard([{ ...offer("a", "Santa Maria di Leuca", 400), dest_iata: null }]);
  const row = screen.getByRole("button", { expanded: true });
  expect(within(row).getByText("Santa Maria di Leuca")).toBeInTheDocument();
});
