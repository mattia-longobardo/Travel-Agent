"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { login } from "@/lib/auth";
import { Input } from "@/components/ui/input";
import { TravelMark } from "@/components/Brand";
import { SplitFlap } from "@/components/SplitFlap";

// Decorative departures board of the login screen: places only, no prices or times.
const DEPARTURES = [["TFN", "Tenerife"], ["LIS", "Lisbona"], ["PDL", "Azzorre"], ["VIE", "Vienna"], ["ATH", "Atene"], ["KEF", "Reykjavik"]];

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [p, setP] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [err, setErr] = useState("");
  const router = useRouter();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (await login(email, p)) router.push("/");
    else setErr("Credenziali non valide");
  }

  return (
    <main className="grid min-h-dvh bg-card lg:grid-cols-[minmax(0,1.2fr)_minmax(26rem,1fr)]">
      <section className="flex flex-col gap-6 bg-board px-4 py-5 text-flap-text sm:px-10 lg:gap-8 lg:py-8">
        <div className="flex items-center gap-3 text-base font-bold text-white">
          <TravelMark />
          Travel Agent
        </div>
        <div aria-hidden="true" className="flex flex-col gap-1.5 lg:my-auto">
          <div className="grid grid-cols-[4rem_1fr] gap-4 border-b border-board-rule pb-2 text-xs font-semibold text-board-muted sm:grid-cols-[6rem_1fr]">
            <span>Volo</span><span>Destinazione</span>
          </div>
          {DEPARTURES.map(([code, city], i) => (
            <div key={code} className={"grid grid-cols-[4rem_1fr] items-center gap-4 py-1 sm:grid-cols-[6rem_1fr]" + (i > 2 ? " hidden lg:grid" : "")}>
              <SplitFlap text={code} size={16} />
              <SplitFlap text={city} cells={10} size={16} />
            </div>
          ))}
        </div>
        <p className="hidden max-w-[44ch] text-[15px] text-board-muted lg:block">
          <b className="font-semibold text-white">Descrivi il viaggio, l&apos;agente cerca e confronta le offerte.</b>{" "}
          Voli, hotel e pacchetti ordinati per valore.
        </p>
      </section>
      <section className="flex items-start justify-center px-4 py-8 sm:items-center sm:px-12">
        <form onSubmit={submit} className="flex w-full max-w-sm flex-col gap-5">
          <div>
            <h1 className="text-3xl font-bold">Accedi</h1>
            <p className="mt-1 text-muted-foreground">Entra per vedere i tuoi viaggi</p>
          </div>
          <label className="flex flex-col gap-1.5 text-sm font-semibold">
            Email
            <Input type="email" autoComplete="email" placeholder="La tua email" value={email}
              onChange={(e) => setEmail(e.target.value)} className="h-12 text-base" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-semibold">
            Password
            <span className="relative">
              <Input
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                placeholder="La tua password"
                value={p}
                onChange={(e) => setP(e.target.value)}
                className="h-12 pr-12 text-base"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? "Nascondi password" : "Mostra password"}
                aria-pressed={showPassword}
                className="absolute right-1.5 top-1/2 grid size-9 -translate-y-1/2 place-items-center rounded-[3px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              >
                {showPassword ? <EyeOff aria-hidden="true" className="size-4" /> : <Eye aria-hidden="true" className="size-4" />}
              </button>
            </span>
          </label>
          {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
          <Link href="/reset-password" className="-mt-2 w-fit text-sm font-semibold underline-offset-4 hover:underline">
            Password dimenticata?
          </Link>
          <button type="submit"
            className="h-12 rounded-[3px] bg-sign text-base font-bold text-primary transition-colors hover:bg-sign-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
            Accedi
          </button>
          <p className="border-t pt-4 text-sm text-muted-foreground">
            L&apos;accesso è solo su invito. Per un account chiedi all&apos;amministratore.
          </p>
        </form>
      </section>
    </main>
  );
}
