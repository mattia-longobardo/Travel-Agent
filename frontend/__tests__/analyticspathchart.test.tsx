import { render, screen } from "@testing-library/react";
import { AnalyticsPathChart } from "@/components/admin/AnalyticsPathChart";

test("empty paths shows empty state", () => {
  render(<AnalyticsPathChart paths={[]} />);
  expect(screen.getByText(/nessun percorso/i)).toBeInTheDocument();
});

test("renders with paths", () => {
  render(<AnalyticsPathChart paths={[{ path: ["intake", "scout"], count: 5, avg_latency_ms: 100, avg_tokens: 20 }]} />);
  expect(screen.getByText("intake")).toBeInTheDocument();
  expect(screen.getByText("scout")).toBeInTheDocument();
  expect(screen.getByTestId("path-row")).toHaveTextContent(/5 run · 100 ms · 20 tok/i);
});

const p = (path: string[], count: number) => ({ path, count, avg_latency_ms: 1, avg_tokens: 1 });

test("the same node keeps the same color in every row", () => {
  render(<AnalyticsPathChart paths={[p(["intake", "scout", "hotel"], 5), p(["scout", "intake"], 3)]} />);
  const colors = (name: string) => screen.getAllByText(name).map((el) => el.getAttribute("data-node-color"));
  expect(new Set(colors("intake")).size).toBe(1);
  expect(new Set(colors("scout")).size).toBe(1);
  expect(colors("intake")[0]).not.toBe(colors("scout")[0]);
  // Text stays in the foreground color; the node color is only on the border and dot.
  expect(screen.getAllByText("intake")[0]).toHaveClass("text-foreground");
});

test("says how many paths are hidden beyond the first 12", () => {
  const paths = Array.from({ length: 15 }, (_, i) => p([`node${i}`], 20 - i));
  render(<AnalyticsPathChart paths={paths} />);
  expect(screen.getAllByTestId("path-row")).toHaveLength(12);
  expect(screen.getByText("+3 altri percorsi (21 run)")).toBeInTheDocument();
});
