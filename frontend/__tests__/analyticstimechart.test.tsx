import { render, screen } from "@testing-library/react";
vi.mock("recharts", () => {
  const P = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>;
  return { ResponsiveContainer: P, BarChart: P, Bar: () => null,
    XAxis: () => null, YAxis: () => null, Tooltip: () => null, Legend: () => null, CartesianGrid: () => null };
});
import { AnalyticsTimeChart } from "@/components/admin/AnalyticsTimeChart";

test("renders empty state with no data", () => {
  render(<AnalyticsTimeChart data={[]} />);
  expect(screen.getByText(/nessun dato/i)).toBeInTheDocument();
});

test("renders the chart container with data", () => {
  render(<AnalyticsTimeChart data={[{ day: "2026-06-01", runs: 3, successes: 1, errors: 1, cancelled: 1,
    tokens: 100, avg_latency_ms: 300, estimated_cost_usd: 0.01, has_unpriced: false }]} />);
  expect(screen.queryByText(/nessun dato/i)).not.toBeInTheDocument();
  expect(screen.getByLabelText(/esiti dei run/i)).toBeInTheDocument();
});

test("exposes a summary and an sr-only data table", () => {
  render(<AnalyticsTimeChart data={[
    { day: "2026-06-01", runs: 3, successes: 2, errors: 1, cancelled: 0, tokens: 1, avg_latency_ms: 1, estimated_cost_usd: 0, has_unpriced: false },
    { day: "2026-06-02", runs: 1, successes: 0, errors: 0, cancelled: 1, tokens: 1, avg_latency_ms: 1, estimated_cost_usd: 0, has_unpriced: false },
  ]} />);
  expect(screen.getByRole("img")).toHaveAccessibleName(
    "Esiti dei run per giorno: 2 riusciti, 1 errori tecnici, 1 annullati; successo 66.7%.");
  const table = screen.getByRole("table");
  expect(table).toHaveClass("sr-only");
  expect(screen.getByRole("rowheader", { name: "1 giu 2026" })).toBeInTheDocument();
});

test("uses the semantic outcome tokens in the legend", () => {
  const { container } = render(<AnalyticsTimeChart data={[{ day: "2026-06-01", runs: 1, successes: 1, errors: 0,
    cancelled: 0, tokens: 1, avg_latency_ms: 1, estimated_cost_usd: 0, has_unpriced: false }]} />);
  const swatches = [...container.querySelectorAll("li > span[aria-hidden]")].map((el) => (el as HTMLElement).style.backgroundColor);
  expect(swatches).toEqual(["var(--chart-success)", "var(--chart-error)", "var(--chart-cancelled)"]);
});
