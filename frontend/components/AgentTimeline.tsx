"use client";
import { motion } from "framer-motion";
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

export function AgentTimeline({ steps }: { steps: AgentStep[] }) {
  const latest = new Map<string, AgentStep>();
  steps.forEach((s) => latest.set(s.agent, s));

  return (
    <section aria-label="Agenti al lavoro" className="flex flex-col gap-3">
      <div role="status" aria-label="Sto elaborando" className="flex items-center gap-2.5 text-sm">
        <span className="grid size-6 place-items-center rounded-[3px] bg-sign text-primary">
          <Sparkles aria-hidden="true" className="size-3.5" />
        </span>
        <span className="font-bold">Agente</span>
        <span className="text-muted-foreground">sta cercando…</span>
      </div>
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
