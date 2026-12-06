import type { AnalyticsDay, RunSpan } from "@/lib/types";

export type Granularity = "day" | "week" | "month";

/** One bar of the analytics charts: a day, an ISO week (from Monday) or a calendar month. */
export type ChartBucket = AnalyticsDay & { granularity: Granularity; tick: string; label: string };

const DAY_MS = 86_400_000;
const parse = (iso: string) => new Date(`${iso}T00:00:00Z`);
const iso = (d: Date) => d.toISOString().slice(0, 10);

/** Day up to 90 days, week up to 1 year, month beyond. */
export function granularityFor(days: AnalyticsDay[]): Granularity {
  if (days.length < 2) return "day";
  const span = (parse(days[days.length - 1].day).getTime() - parse(days[0].day).getTime()) / DAY_MS + 1;
  return span > 365 ? "month" : span > 90 ? "week" : "day";
}

function bucketStart(day: string, g: Granularity): string {
  const d = parse(day);
  if (g === "month") return `${day.slice(0, 7)}-01`;
  if (g === "week") return iso(new Date(d.getTime() - ((d.getUTCDay() + 6) % 7) * DAY_MS));
  return day;
}

const fmt = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("it-IT", { timeZone: "UTC", ...opts });
const dayMonth = fmt({ day: "numeric", month: "short" });
const dayMonthYear = fmt({ day: "numeric", month: "short", year: "numeric" });
const monthYear = fmt({ month: "short", year: "numeric" });
const monthShortYear = fmt({ month: "short", year: "2-digit" });

/** Aggregate the daily rows into chart buckets with it-IT tick and tooltip labels. */
export function bucketDays(days: AnalyticsDay[]): ChartBucket[] {
  const g = granularityFor(days);
  const buckets = new Map<string, AnalyticsDay & { latencySum: number }>();
  for (const d of days) {
    const key = bucketStart(d.day, g);
    const b = buckets.get(key) ?? {
      day: key, runs: 0, successes: 0, errors: 0, cancelled: 0, tokens: 0,
      avg_latency_ms: 0, estimated_cost_usd: 0, has_unpriced: false, latencySum: 0,
    };
    b.runs += d.runs;
    b.successes += d.successes;
    b.errors += d.errors;
    b.cancelled += d.cancelled;
    b.tokens += d.tokens;
    b.estimated_cost_usd += d.estimated_cost_usd;
    b.has_unpriced ||= d.has_unpriced;
    b.latencySum += d.avg_latency_ms * d.runs;
    buckets.set(key, b);
  }
  const rows = [...buckets.values()];
  const multiYear = rows.length > 0 && rows[0].day.slice(0, 4) !== rows[rows.length - 1].day.slice(0, 4);
  return rows.map(({ latencySum, ...b }, i) => {
    const date = parse(b.day);
    const newYear = i === 0 || rows[i - 1].day.slice(0, 4) !== b.day.slice(0, 4);
    const tick = g === "month" ? monthShortYear.format(date)
      : multiYear && newYear ? dayMonthYear.format(date) : dayMonth.format(date);
    const label = g === "month" ? monthYear.format(date)
      : g === "week" ? `Settimana dal ${dayMonthYear.format(date)}` : dayMonthYear.format(date);
    return {
      ...b, granularity: g, tick, label,
      avg_latency_ms: b.runs ? Math.round(latencySum / b.runs) : 0,
      estimated_cost_usd: Math.round(b.estimated_cost_usd * 1e6) / 1e6,
    };
  });
}

export const GRANULARITY_LABEL: Record<Granularity, string> = {
  day: "per giorno", week: "per settimana", month: "per mese",
};

export type ProviderStat = { provider: string; calls: number; failures: number; avgMs: number; lastError: string | null };

/** MCP calls per search provider across the runs of a chat, most failures first. */
export function providerStats(runs: { spans?: RunSpan[] | null }[]): ProviderStat[] {
  const acc = new Map<string, ProviderStat & { totalMs: number }>();
  for (const span of runs.flatMap((r) => r.spans ?? [])) {
    if (span.kind !== "mcp") continue;
    const provider = span.provider || span.name.split("__")[0];
    const s = acc.get(provider) ?? { provider, calls: 0, failures: 0, avgMs: 0, lastError: null, totalMs: 0 };
    s.calls += 1;
    s.totalMs += span.ms;
    if (!span.ok) { s.failures += 1; s.lastError = span.error ?? s.lastError; }
    acc.set(provider, s);
  }
  return [...acc.values()]
    .map(({ totalMs, ...s }) => ({ ...s, avgMs: Math.round(totalMs / s.calls) }))
    .sort((a, b) => b.failures - a.failures || b.calls - a.calls || a.provider.localeCompare(b.provider));
}
