import { render, screen } from "@testing-library/react";
import { OverBudgetBanner, noneWithinBudget } from "@/components/OverBudgetBanner";
import type { PackageCardData } from "@/lib/types";

const card = (over_budget?: boolean) => ({ id: "x", price_per_person: 500, over_budget }) as unknown as PackageCardData;

test("banner only when every result is above the budget", () => {
  expect(noneWithinBudget([card(true), card(true)])).toBe(true);
  expect(noneWithinBudget([card(true), card(false)])).toBe(false);
  expect(noneWithinBudget([card(undefined)])).toBe(false); // cards saved before the flag
  expect(noneWithinBudget([])).toBe(false);
});

test("banner tells the user no option fits the budget", () => {
  render(<OverBudgetBanner />);
  expect(screen.getByRole("status")).toHaveTextContent(/nessuna opzione entro il tuo budget/i);
});
