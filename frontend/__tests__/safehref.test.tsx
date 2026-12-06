import { render, screen } from "@testing-library/react";
import { safeHref } from "@/lib/utils";
import { PackageCard } from "@/components/PackageCard";

test("safeHref allows http(s) and the click-time checkout path only", () => {
  expect(safeHref("javascript:alert(1)", "https://a.example/x")).toBe("https://a.example/x");
  expect(safeHref("/api/go/checkout?pricing_id=P")).toBe("/api/go/checkout?pricing_id=P");
  expect(safeHref("/other", "data:text/html,x", "JAVASCRIPT:alert(1)", null)).toBeUndefined();
});

test("a card with a click-time checkout link renders it as the booking href", () => {
  const href = "/api/go/checkout?pricing_id=P&rate_id=R&fallback=https%3A%2F%2Fwww.it.lastminute.com%2Fflights";
  render(<PackageCard data={{ id: "p", kind: "package", destination: "Tenerife (TFS)", price_per_person: 300,
    price_total: 600, currency: "EUR", nights: 7, booking_url: href } as never} />);
  expect(screen.getAllByRole("link").some((a) => a.getAttribute("href") === href)).toBe(true);
});
