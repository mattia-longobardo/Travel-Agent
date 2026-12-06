import { bucketDays, granularityFor, providerStats } from "@/lib/chartData";
import type { AnalyticsDay } from "@/lib/types";

function days(from: string, n: number): AnalyticsDay[] {
  const start = new Date(`${from}T00:00:00Z`).getTime();
  return Array.from({ length: n }, (_, i) => ({
    day: new Date(start + i * 86_400_000).toISOString().slice(0, 10),
    runs: 2, successes: 1, errors: 1, cancelled: 0, tokens: 10, avg_latency_ms: 100,
    estimated_cost_usd: 0.5, has_unpriced: i === 3,
  }));
}

test("keeps days up to 90 days with it-IT ticks", () => {
  const b = bucketDays(days("2026-11-01", 30));
  expect(b).toHaveLength(30);
  expect(b[0].granularity).toBe("day");
  expect(b[0].tick).toBe("1 nov");
  expect(b[0].label).toBe("1 nov 2026");
});

test("aggregates by ISO week beyond 90 days", () => {
  const b = bucketDays(days("2026-01-05", 91)); // a Monday
  expect(granularityFor(days("2026-01-05", 91))).toBe("week");
  expect(b).toHaveLength(13);
  expect(b[0]).toMatchObject({ day: "2026-01-05", runs: 14, successes: 7, tokens: 70,
    estimated_cost_usd: 3.5, has_unpriced: true, avg_latency_ms: 100 });
  expect(b[0].label).toBe("Settimana dal 5 gen 2026");
});

test("aggregates by month beyond a year and shows the year in ticks", () => {
  const b = bucketDays(days("2025-11-15", 400));
  expect(b[0].granularity).toBe("month");
  expect(b[0]).toMatchObject({ day: "2025-11-01", runs: 32 });
  expect(b[0].tick).toBe("nov 25");
  expect(b.reduce((n, x) => n + x.runs, 0)).toBe(800);
});

test("adds the year to day ticks only where the year changes", () => {
  const b = bucketDays(days("2026-12-30", 4));
  expect(b.map((x) => x.tick)).toEqual(["30 dic 2026", "31 dic", "1 gen 2027", "2 gen"]);
});

test("providerStats counts MCP calls and failures per provider, worst first", () => {
  const mcp = (provider: string, ok: boolean, ms: number, error?: string) =>
    ({ kind: "mcp" as const, name: `${provider}__search`, provider, start_ms: 0, ms, ok, error });
  const stats = providerStats([
    { spans: [mcp("kiwi", true, 100), mcp("trivago", false, 300, "TimeoutError"), { kind: "node", name: "intake", start_ms: 0, ms: 5, ok: true }] },
    { spans: [mcp("kiwi", true, 300), mcp("trivago", true, 100)] },
    { spans: null },
  ]);
  expect(stats).toEqual([
    { provider: "trivago", calls: 2, failures: 1, avgMs: 200, lastError: "TimeoutError" },
    { provider: "kiwi", calls: 2, failures: 0, avgMs: 200, lastError: null },
  ]);
});
