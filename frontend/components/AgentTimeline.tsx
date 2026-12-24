"use client";
import { useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import {
  Brain,
  Check,
  CircleAlert,
  Clock3,
  Hotel,
  Map as MapIcon,
  PackageCheck,
  Plane,
  Sparkles,
  WalletCards,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { AgentName, AgentStep } from "@/lib/types";

const AGENT_ICON: Record<AgentName, typeof Brain> = {
  understand: Brain,
  ask: Brain,
  plan: MapIcon,
  choose: MapIcon,
  intake: Brain,
  scout: MapIcon,
  flight: Plane,
  hotel: Hotel,
  package: PackageCheck,
  optimizer: WalletCards,
  presenter: Sparkles,
};

type PhaseKey = "understand" | "plan" | "search" | "rank";

export const PHASES: {
  key: PhaseKey;
  label: string;
  icon: typeof Brain;
  motion: string;
  agents: AgentName[];
  phrases: string[];
}[] = [
  {
    key: "understand", label: "Capire", icon: Brain, motion: "phase-think",
    agents: ["understand", "ask", "intake"],
    phrases: [
      "Leggo tra le righe della tua richiesta…",
      "Prendo appunti sul taccuino di viaggio…",
      "Traduco i tuoi desideri in date e aeroporti…",
    ],
  },
  {
    key: "plan", label: "Pianificare", icon: MapIcon, motion: "phase-bob",
    agents: ["plan", "choose", "scout"],
    phrases: [
      "Apro la mappa e cerchio le mete migliori…",
      "Studio le rotte come un controllore di volo…",
      "Metto in fila date, notti e budget…",
    ],
  },
  {
    key: "search", label: "Cercare", icon: Plane, motion: "phase-fly",
    agents: ["flight", "hotel", "package"],
    phrases: [
      "Busso alle porte di compagnie aeree e hotel…",
      "Scruto il tabellone delle partenze…",
      "Tratto con i fornitori (con gentilezza)…",
      "Controllo che la valigia stia nel budget…",
    ],
  },
  {
    key: "rank", label: "Ordinare", icon: WalletCards, motion: "phase-shuffle",
    agents: ["optimizer", "presenter"],
    phrases: [
      "Metto in fila le offerte, dalla migliore in giù…",
      "Confronto i prezzi con la calcolatrice in mano…",
      "Lucido le proposte prima di mostrartele…",
    ],
  },
];

const PHRASE_MS = 2800;

function phaseIndex(steps: AgentStep[]): number {
  // The phase of the newest running step; else the newest step; else "Capire".
  const pick = [...steps].reverse().find((s) => s.status === "running") ?? steps.at(-1);
  const i = pick ? PHASES.findIndex((p) => p.agents.includes(pick.agent)) : 0;
  return Math.max(i, 0);
}

function PhasePhrase({ phrases }: { phrases: string[] }) {
  const reduced = useReducedMotion();
  const [i, setI] = useState(0);
  useEffect(() => {
    if (reduced) return;
    const t = setInterval(() => setI((n) => (n + 1) % phrases.length), PHRASE_MS);
    return () => clearInterval(t);
  }, [reduced, phrases.length]);
  return (
    <motion.span
      key={i}
      aria-hidden="true"
      data-testid="phase-phrase"
      initial={reduced ? false : { opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      className="text-muted-foreground"
    >
      {phrases[i]}
    </motion.span>
  );
}

export function AgentTimeline({ steps }: { steps: AgentStep[] }) {
  const latest = new Map<string, AgentStep>();
  steps.forEach((s) => latest.set(s.agent, s));
  const current = phaseIndex(steps);
  const phase = PHASES[current];

  return (
    <section aria-label="Agenti al lavoro" className="flex flex-col gap-3">
      <div role="status" aria-label="Sto elaborando" className="flex items-center gap-2.5 text-sm">
        <span className="grid size-6 shrink-0 place-items-center overflow-hidden rounded-[3px] bg-sign text-primary">
          <phase.icon aria-hidden="true" className={cn("size-3.5", phase.motion)} />
        </span>
        <span className="font-bold">{phase.label}</span>
        <span className="sr-only">Fase {current + 1} di {PHASES.length}</span>
        {/* Re-mounted per phase so the phrases start again from the first one. */}
        <PhasePhrase key={phase.key} phrases={phase.phrases} />
      </div>
      <ol aria-label="Fasi della ricerca" className="flex flex-wrap gap-1.5 pl-[2.125rem]">
        {PHASES.map((p, i) => (
          <li
            key={p.key}
            data-testid={`phase-${p.key}`}
            data-state={i < current ? "done" : i === current ? "current" : "todo"}
            aria-current={i === current ? "step" : undefined}
            className={cn(
              "flex items-center gap-1 rounded-[3px] px-2 py-0.5 text-xs font-semibold",
              i < current && "bg-muted text-go-ink",
              i === current && "bg-primary text-sign",
              i > current && "border border-dashed border-border text-muted-foreground",
            )}
          >
            {i < current && <Check aria-hidden="true" className="size-3" />}
            {p.label}
          </li>
        ))}
      </ol>
      <ol className="flex flex-col gap-1.5 pl-[2.125rem]">
        {[...latest.values()].map((s) => {
          const Icon = AGENT_ICON[s.agent] || Brain;
          return (
            <motion.li
              key={s.agent}
              data-testid={`step-${s.agent}`}
              data-status={s.status}
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              className="flex items-center gap-2.5 text-sm"
            >
              <span className={cn(
                "grid size-5 place-items-center",
                s.status === "done" && "text-go-ink",
                s.status === "running" && "text-foreground",
                s.status === "error" && "text-destructive",
              )}>
                {s.status === "done" && <Check aria-hidden="true" className="size-4" />}
                {s.status === "running" && <Clock3 aria-hidden="true" className="size-4 motion-safe:animate-pulse" />}
                {s.status === "error" && <CircleAlert aria-hidden="true" className="size-4" />}
              </span>
              <Icon aria-hidden="true" className="size-4 text-muted-foreground" />
              <span className={s.status === "done" ? "text-muted-foreground" : "font-semibold"}>{s.label}</span>
            </motion.li>
          );
        })}
      </ol>
    </section>
  );
}
