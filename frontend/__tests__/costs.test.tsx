import { render, screen, fireEvent, waitFor } from "@testing-library/react";
const push = vi.fn();
const replace = vi.fn();
const router = { push, replace };
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("recharts", () => {
  const P = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>;
  return { ResponsiveContainer: P, BarChart: P, Bar: () => null,
    XAxis: () => null, YAxis: () => null, Tooltip: () => null, CartesianGrid: () => null };
});
vi.mock("@/lib/api", () => ({
  me: vi.fn().mockResolvedValue({ id: 1, is_admin: true }),
  adminCosts: vi.fn().mockResolvedValue({ runs: 3, prompt_tokens: 35, completion_tokens: 15, total_tokens: 50,
    estimated_cost_usd: 0.0105, has_unpriced: false,
    by_day: [{ day: "2026-06-01", runs: 3, tokens: 50, estimated_cost_usd: 0.0105, has_unpriced: false }],
    models: [{ model: "gpt-5.4", runs: 3, prompt_tokens: 35, completion_tokens: 15, total_tokens: 50,
      cached_tokens: 0, cost_usd: 0.0105, cost_per_run_usd: 0.0035 }] }),
  adminCostOwners: vi.fn().mockResolvedValue([{ id: 2, username: "bob" }]),
}));
import * as api from "@/lib/api";
import AdminCosts from "@/app/admin/costs/page";

beforeEach(() => {
  vi.clearAllMocks();
});

test("renders cost KPIs, chart and models", async () => {
  render(<AdminCosts />);
  await waitFor(() => expect(screen.getAllByText("gpt-5.4").length).toBeGreaterThan(0));
  expect(screen.getByText("Costo stimato")).toBeInTheDocument();
  expect(screen.getByText("Costo nel periodo")).toBeInTheDocument();
  expect(screen.getByText(/analisi delle chat .* phoenix/i)).toBeInTheDocument();
  expect(screen.queryByText(/percorsi|chat nel periodo|dettaglio errori/i)).not.toBeInTheDocument();
});

test("period and user filters refetch the costs", async () => {
  render(<AdminCosts />);
  await waitFor(() => expect(api.adminCosts).toHaveBeenCalledWith("30d", undefined));
  fireEvent.click(screen.getByRole("button", { name: "7g" }));
  await waitFor(() => expect(api.adminCosts).toHaveBeenCalledWith("7d", undefined));
  await screen.findByRole("option", { name: "bob" });
  fireEvent.change(screen.getByLabelText("Utente"), { target: { value: "2" } });
  await waitFor(() => expect(api.adminCosts).toHaveBeenCalledWith("7d", 2));
});

test("a non-admin is sent back home", async () => {
  vi.mocked(api.me).mockResolvedValueOnce({ id: 2, is_admin: false } as Awaited<ReturnType<typeof api.me>>);
  render(<AdminCosts />);
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
  expect(api.adminCosts).not.toHaveBeenCalled();
});

test("a failed load shows retry and no stale data", async () => {
  render(<AdminCosts />);
  await waitFor(() => expect(screen.getAllByText("gpt-5.4").length).toBeGreaterThan(0));
  vi.mocked(api.adminCosts).mockRejectedValueOnce(new Error("offline"));
  await screen.findByRole("option", { name: "bob" });
  fireEvent.change(screen.getByLabelText("Utente"), { target: { value: "2" } });
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/costi non sono disponibili/i);
  expect(screen.queryByText("gpt-5.4")).not.toBeInTheDocument();
  expect(screen.queryByText("Costo stimato")).not.toBeInTheDocument();  // no zero KPIs next to the error
  fireEvent.click(screen.getByRole("button", { name: /riprova/i }));
  await waitFor(() => expect(screen.getAllByText("gpt-5.4").length).toBeGreaterThan(0));
});
