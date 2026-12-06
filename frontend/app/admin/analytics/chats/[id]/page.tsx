"use client";
import { use, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, RefreshCw } from "lucide-react";
import { me, adminChatDetail } from "@/lib/api";
import type { AnalyticsChatDetail } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MessageBubble } from "@/components/MessageBubble";
import { PathChips } from "@/components/AnalyticsPathGraph";
import { AnalyticsHeader, ANALYTICS_WIDTH, BoardKpi as Kpi, KpiBoard, Segmented } from "@/components/admin/AnalyticsChrome";
import { StatusText, TABLE_HEAD } from "@/components/admin/ChartParts";
import { providerStats } from "@/lib/chartData";

function fmtLatency(ms: number): string {
  if (!ms) return "0 ms";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)} ms`;
}
function fmtNum(n: number): string {
  return (n ?? 0).toLocaleString("it-IT");
}
function fmtUsd(n: number): string {
  return `$${n.toFixed(n < 0.01 ? 4 : 2)}`;
}
function fmtCost(n: number | null): string {
  return n == null ? "n/d" : fmtUsd(n);
}
function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" });
}

type TabKey = "transcript" | "stats";
const RANGE_LABELS: Record<string, string> = {
  "7d": "ultimi 7 giorni",
  "30d": "ultimi 30 giorni",
  "90d": "ultimi 90 giorni",
  all: "intera durata della chat",
};

export default function AdminChatDetail({ params }: { params: Promise<{ id: string }> }) {
  // Next.js 16: route params are a Promise; unwrap with React `use()` in client components.
  const { id } = use(params);
  const chatId = Number(id);
  const router = useRouter();
  const searchParams = useSearchParams();
  const requestedRange = searchParams.get("range") ?? "30d";
  const range = requestedRange in RANGE_LABELS ? requestedRange : "30d";
  const [data, setData] = useState<AnalyticsChatDetail | null>(null);
  const [tab, setTab] = useState<TabKey>("transcript");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const u = await me();
      if (!u || !u.is_admin) { router.replace("/"); return; }
      setData(await adminChatDetail(chatId, range));
    } catch {
      setError("Non è stato possibile caricare il dettaglio della chat.");
    } finally {
      setLoading(false);
    }
  }, [router, chatId, range]);

  useEffect(() => {
    const timeout = window.setTimeout(() => { void loadDetail(); }, 0);
    return () => window.clearTimeout(timeout);
  }, [loadDetail]);

  const providers = data ? providerStats(data.runs) : [];

  return (
    <main className="bg-background min-h-screen">
      <AnalyticsHeader title={data?.chat.title ?? "Chat"} subtitle="Dettaglio chat" onBack={() => router.back()} />
      <div className={`${ANALYTICS_WIDTH} flex flex-col gap-6 py-6 md:py-8`}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0 text-sm text-muted-foreground">
            <p>{data ? `Proprietario: ${data.chat.owner_username} · Chat creata: ${fmtDate(data.chat.created_at)}` : "Caricamento…"}</p>
            <p className="text-xs">Messaggi, run e metriche: {RANGE_LABELS[data?.range ?? range]}.</p>
          </div>
          <Segmented<TabKey> label="Vista" value={tab} onChange={setTab}
            options={[{ value: "transcript", label: "Transcript" }, { value: "stats", label: "Statistiche" }]} />
        </div>

        {error && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[3px] border-l-4 border-destructive bg-card px-4 py-3 text-sm">
            <AlertCircle aria-hidden className="size-4 text-destructive" />
            <span className="min-w-0 flex-1">{error}</span>
            <Button type="button" variant="outline" size="sm" className="gap-2" onClick={() => void loadDetail()}>
              <RefreshCw aria-hidden className="size-3.5" /> Riprova
            </Button>
          </div>
        )}

        {tab === "transcript" && (
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
            {loading && <p className="text-center text-sm text-muted-foreground">Caricamento…</p>}
            {data?.messages.map((m, i) => (
              <div key={i} className="flex flex-col gap-1">
                <MessageBubble role={m.role} content={m.content} createdAt={m.created_at} />
                {m.tool_calls != null && (
                  <details className="mx-auto w-full max-w-3xl rounded-[3px] border bg-card px-3 py-2 text-xs">
                    <summary className="cursor-pointer text-muted-foreground">Tool calls</summary>
                    <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-words">{JSON.stringify(m.tool_calls, null, 2)}</pre>
                  </details>
                )}
              </div>
            ))}
            {data && data.messages.length === 0 && (
              <p className="text-center text-sm text-muted-foreground">Nessun messaggio.</p>
            )}
          </div>
        )}

        {tab === "stats" && data && (
          <div className="flex flex-col gap-6">
            <KpiBoard className="lg:grid-cols-4">
              <Kpi label="Messaggi" value={fmtNum(data.stats.message_count)} />
              <Kpi label="Run" value={fmtNum(data.stats.run_count)} />
              <Kpi
                label="Successo"
                value={`${(data.stats.success_rate * 100).toFixed(1)}%`}
                sub={`${data.stats.success_count} ok · ${data.stats.error_count} errori · ${data.stats.cancelled_count} annullati`}
              />
              <Kpi
                label="Costo stimato"
                value={data.stats.has_unpriced && data.stats.estimated_cost_usd === 0 ? "n/d" : fmtUsd(data.stats.estimated_cost_usd)}
                sub={data.stats.has_unpriced ? "Totale parziale: modelli senza tariffa esclusi" : undefined}
              />
              <Kpi label="Latenza media" value={fmtLatency(data.stats.avg_latency_ms)} />
              <Kpi label="Token totali" value={fmtNum(data.stats.total_tokens)} />
              <Kpi label="Token input" value={fmtNum(data.stats.prompt_tokens)} />
              <Kpi label="Token output" value={fmtNum(data.stats.completion_tokens)} />
            </KpiBoard>

            <Card>
              <CardHeader>
                <CardTitle>Provider di ricerca</CardTitle>
                <p className="text-xs text-muted-foreground">Chiamate MCP dei run di questa chat. I run registrati prima della v0.3.0 non hanno questo dettaglio.</p>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                {providers.length === 0 ? (
                  <p className="py-6 text-center text-sm text-muted-foreground">Nessuna chiamata ai provider registrata.</p>
                ) : (
                  <table className="w-full min-w-[560px] text-sm tabular-nums">
                    <thead>
                      <tr className={TABLE_HEAD}>
                        <th className="py-2 pr-3 font-semibold">Provider</th>
                        <th className="py-2 pr-3 text-right font-semibold">Chiamate</th>
                        <th className="py-2 pr-3 text-right font-semibold">Tempo medio</th>
                        <th className="py-2 pr-3 font-semibold">Stato</th>
                      </tr>
                    </thead>
                    <tbody>
                      {providers.map((p) => (
                        <tr key={p.provider} className="border-b align-top last:border-0">
                          <td className="py-2.5 pr-3 font-mono font-semibold">{p.provider}</td>
                          <td className="py-2.5 pr-3 text-right">{fmtNum(p.calls)}</td>
                          <td className="py-2.5 pr-3 text-right whitespace-nowrap">{fmtLatency(p.avgMs)}</td>
                          <td className="py-2.5 pr-3">
                            {p.failures
                              ? <StatusText tone="error">{p.failures === 1 ? "1 guasto" : `${p.failures} guasti`} su {p.calls}</StatusText>
                              : <StatusText tone="success">Nessun guasto</StatusText>}
                            {p.lastError && <div className="mt-1 max-w-[28rem] pl-[15px] font-mono text-xs text-destructive break-words">{p.lastError}</div>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader><CardTitle>Run</CardTitle></CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm tabular-nums">
                  <thead>
                    <tr className={TABLE_HEAD}>
                      <th className="py-2 pr-3 font-semibold">Quando</th>
                      <th className="py-2 pr-3 font-semibold">Percorso</th>
                      <th className="py-2 pr-3 text-right font-semibold">Token</th>
                      <th className="py-2 pr-3 text-right font-semibold">Latenza</th>
                      <th className="py-2 pr-3 text-right font-semibold">Costo</th>
                      <th className="py-2 pr-3 font-semibold">Modello</th>
                      <th className="py-2 pr-3 font-semibold">Esito</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.runs.map((r, i) => (
                      <tr key={i} className="border-b align-top last:border-0">
                        <td className="py-2.5 pr-3 whitespace-nowrap text-muted-foreground">{fmtDate(r.created_at)}</td>
                        <td className="py-2.5 pr-3"><PathChips path={r.node_path} /></td>
                        <td className="py-2.5 pr-3 text-right">{fmtNum(r.total_tokens)}</td>
                        <td className="py-2.5 pr-3 text-right whitespace-nowrap">{fmtLatency(r.latency_ms)}</td>
                        <td className="py-2.5 pr-3 text-right whitespace-nowrap">{fmtCost(r.cost_usd)}</td>
                        <td className="py-2.5 pr-3 whitespace-nowrap font-mono text-xs text-muted-foreground">{r.model ?? "—"}</td>
                        <td className="py-2.5 pr-3">
                          <StatusText tone={r.outcome}>
                            {r.outcome === "success" ? "OK" : r.outcome === "error" ? "Errore" : "Annullato"}
                          </StatusText>
                          {r.outcome === "error" && r.error && (
                            <div className="mt-1 max-w-[22rem] pl-[15px] font-mono text-xs text-destructive break-words">{r.error}</div>
                          )}
                        </td>
                      </tr>
                    ))}
                    {data.runs.length === 0 && (
                      <tr><td colSpan={7} className="py-6 text-center text-sm text-muted-foreground">Nessun run.</td></tr>
                    )}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </main>
  );
}
