"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, RefreshCw } from "lucide-react";
import { me, adminCosts, adminCostOwners } from "@/lib/api";
import type { CostOwner, CostsResult } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { TimeRangeSelector } from "@/components/admin/TimeRangeSelector";
import { AnalyticsCostChart } from "@/components/admin/AnalyticsCostChart";
import { ModelBreakdownTable } from "@/components/admin/ModelBreakdownTable";
import { AnalyticsHeader, ANALYTICS_WIDTH, BoardKpi as Kpi, KpiBoard } from "@/components/admin/AnalyticsChrome";

const fmtNum = (n: number) => (n ?? 0).toLocaleString("it-IT");
const fmtUsd = (n: number) => `$${n.toFixed(n < 0.01 ? 6 : 2)}`;

function ErrorNotice({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[3px] border-l-4 border-destructive bg-card px-4 py-3 text-sm">
      <AlertCircle aria-hidden className="size-4 text-destructive" />
      <span className="min-w-0 flex-1">{message}</span>
      <Button type="button" variant="outline" size="sm" className="gap-2" onClick={onRetry}>
        <RefreshCw aria-hidden className="size-3.5" /> Riprova
      </Button>
    </div>
  );
}

/** Admin LLM costs per period and user. Chat analysis (prompts, answers, tool calls) is in Phoenix. */
export default function AdminCosts() {
  const router = useRouter();
  const [authorized, setAuthorized] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [range, setRange] = useState("30d");
  const [userId, setUserId] = useState<number | "">("");
  const selectedUserId = userId === "" ? undefined : userId;
  const [owners, setOwners] = useState<CostOwner[]>([]);
  const [costs, setCosts] = useState<CostsResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const request = useRef(0);

  const loadIdentity = useCallback(async () => {
    setAuthError(null);
    try {
      const user = await me();
      if (!user || !user.is_admin) {
        router.replace("/");
        return;
      }
      setAuthorized(true);
      setOwners(await adminCostOwners());
    } catch {
      setAuthError("Non è stato possibile verificare l’accesso o caricare gli utenti.");
    }
  }, [router]);

  useEffect(() => {
    const timeout = window.setTimeout(() => { void loadIdentity(); }, 0);
    return () => window.clearTimeout(timeout);
  }, [loadIdentity]);

  const loadCosts = useCallback(async () => {
    const requestId = ++request.current;
    setLoading(true);
    setError(null);
    setCosts(null);
    try {
      const next = await adminCosts(range, selectedUserId);
      if (requestId === request.current) setCosts(next);
    } catch {
      if (requestId === request.current) setError("I costi non sono disponibili in questo momento.");
    } finally {
      if (requestId === request.current) setLoading(false);
    }
  }, [range, selectedUserId]);

  useEffect(() => {
    if (!authorized) return;
    const timeout = window.setTimeout(() => { void loadCosts(); }, 0);
    return () => window.clearTimeout(timeout);
  }, [authorized, loadCosts]);

  function selectUser(value: string) {
    setUserId(value === "" ? "" : Number(value));
  }

  return (
    <main className="min-h-screen bg-background">
      <AnalyticsHeader title="Costi" subtitle="Token e costo LLM per periodo e utente" onBack={() => router.push("/")} />
      <div className={`${ANALYTICS_WIDTH} flex flex-col gap-6 py-6 md:py-8`}>
        <div className="flex flex-wrap items-center justify-end gap-3">
          <select
            aria-label="Utente"
            className="h-9 rounded-[3px] border border-input bg-card px-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-ring"
            value={userId}
            onChange={(event) => selectUser(event.target.value)}
          >
            <option value="">Tutti gli utenti</option>
            {owners.map((owner) => <option key={owner.id} value={owner.id}>{owner.username}</option>)}
          </select>
          <TimeRangeSelector value={range} onChange={setRange} />
        </div>

        {authError && <ErrorNotice message={authError} onRetry={() => void loadIdentity()} />}
        {error && <ErrorNotice message={error} onRetry={() => void loadCosts()} />}

        {loading && !costs ? (
          <Skeleton className="h-28 w-full" />
        ) : (
          <KpiBoard className="lg:grid-cols-3">
            <Kpi
              label="Costo stimato"
              value={fmtUsd(costs?.estimated_cost_usd ?? 0)}
              sub={costs?.has_unpriced ? "Parziale: tariffa non nota per alcuni run" : "USD nel periodo"}
            />
            <Kpi
              label="Token"
              value={fmtNum(costs?.total_tokens ?? 0)}
              sub={`${fmtNum(costs?.prompt_tokens ?? 0)} in · ${fmtNum(costs?.completion_tokens ?? 0)} out`}
            />
            <Kpi label="Run" value={fmtNum(costs?.runs ?? 0)} sub="risposte dell’agente" />
          </KpiBoard>
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Costo nel periodo</CardTitle>
              <p className="text-xs text-muted-foreground">Oltre 90 giorni le barre sono settimanali, oltre un anno mensili.</p>
            </CardHeader>
            <CardContent>
              {costs ? <AnalyticsCostChart data={costs.by_day} /> : <Skeleton className="h-52 w-full" />}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Modelli</CardTitle></CardHeader>
            <CardContent>
              {costs ? (
                <ModelBreakdownTable data={{
                  items: costs.models,
                  total_cost_usd: costs.models.reduce((n, m) => n + (m.cost_usd ?? 0), 0),
                  has_unpriced: costs.models.some((m) => m.cost_usd == null),
                }} />
              ) : <Skeleton className="h-40 w-full" />}
            </CardContent>
          </Card>
        </div>

        <p className="text-xs text-muted-foreground">
          L’analisi delle chat (messaggi, risposte, chiamate ai provider, tempi) è in Phoenix, progetto travel-agent.
        </p>
      </div>
    </main>
  );
}
