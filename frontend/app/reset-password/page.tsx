"use client";
import { useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { confirmPasswordReset, requestPasswordReset } from "@/lib/auth";
import { Input } from "@/components/ui/input";
import { TravelMark } from "@/components/Brand";

const MIN_LEN = 12;
const BUTTON =
  "h-12 rounded-[3px] bg-sign text-base font-bold text-primary transition-colors hover:bg-sign-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-60";

// The token is in the URL fragment (#...): the browser never sends it to the server.
function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}
const readToken = () => {
  try {
    return decodeURIComponent(window.location.hash.slice(1));
  } catch {
    return ""; // malformed fragment (%-escape): treated as no token
  }
};
const noTokenYet = () => null; // server render: the fragment is not known there

function RequestForm() {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "sent" | "rate_limited" | "error">("idle");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setState("busy");
    const r = await requestPasswordReset(email.trim());
    setState(r === "ok" ? "sent" : r);
  }

  if (state === "sent") {
    return (
      <div className="flex flex-col gap-3" role="status">
        <h1 className="text-3xl font-bold">Controlla la posta</h1>
        <p className="text-muted-foreground">
          Se l&apos;email corrisponde a un account attivo, riceverai un link per reimpostare la password.
          Il link vale un&apos;ora e una sola volta.
        </p>
        <p className="border-t pt-4 text-sm text-muted-foreground">
          Non arriva nulla? Chiedi all&apos;amministratore un link di reset.
        </p>
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div>
        <h1 className="text-3xl font-bold">Password dimenticata</h1>
        <p className="mt-1 text-muted-foreground">Ti mandiamo un link per sceglierne una nuova</p>
      </div>
      <label className="flex flex-col gap-1.5 text-sm font-semibold">
        Email
        <Input type="email" required autoComplete="email" placeholder="La tua email" value={email}
          onChange={(e) => setEmail(e.target.value)} className="h-12 text-base" />
      </label>
      {state === "rate_limited" && <p role="alert" className="text-sm text-destructive">Troppe richieste: riprova tra qualche minuto.</p>}
      {state === "error" && <p role="alert" className="text-sm text-destructive">Richiesta non riuscita, riprova.</p>}
      <button type="submit" disabled={state === "busy"} className={BUTTON}>Invia il link</button>
    </form>
  );
}

function NewPasswordForm({ token }: { token: string }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (pw.length < MIN_LEN) return setErr(`La password deve avere almeno ${MIN_LEN} caratteri`);
    if (pw !== pw2) return setErr("Le due password non coincidono");
    setBusy(true);
    const error = await confirmPasswordReset(token, pw);
    setBusy(false);
    if (error) return setErr(error);
    window.history.replaceState(null, "", "/reset-password"); // drop the used token from the URL
    setDone(true);
  }

  if (done) {
    return (
      <div className="flex flex-col gap-4" role="status">
        <h1 className="text-3xl font-bold">Password aggiornata</h1>
        <p className="text-muted-foreground">Per sicurezza abbiamo chiuso tutte le sessioni aperte: accedi con la nuova password.</p>
        <Link href="/login" className={BUTTON + " grid place-items-center"}>Vai all&apos;accesso</Link>
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div>
        <h1 className="text-3xl font-bold">Nuova password</h1>
        <p className="mt-1 text-muted-foreground">Almeno {MIN_LEN} caratteri</p>
      </div>
      <label className="flex flex-col gap-1.5 text-sm font-semibold">
        Nuova password
        <Input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} className="h-12 text-base" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm font-semibold">
        Ripeti la password
        <Input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} className="h-12 text-base" />
      </label>
      {err && (
        <p role="alert" className="text-sm text-destructive">
          {err}{err.startsWith("Link") && <> · <a href="/reset-password" className="underline">chiedine uno nuovo</a></>}
        </p>
      )}
      <button type="submit" disabled={busy} className={BUTTON}>Salva la password</button>
    </form>
  );
}

export default function ResetPasswordPage() {
  const token = useSyncExternalStore<string | null>(subscribe, readToken, noTokenYet);

  return (
    <main className="flex min-h-dvh flex-col bg-card">
      <header className="flex items-center gap-3 bg-board px-4 py-4 text-base font-bold text-white sm:px-10">
        <TravelMark />
        Travel Agent
      </header>
      <section className="flex flex-1 items-start justify-center px-4 py-10 sm:items-center">
        <div className="flex w-full max-w-sm flex-col gap-6">
          {token === null ? null : token ? <NewPasswordForm token={token} /> : <RequestForm />}
          <Link href="/login" className="text-sm text-muted-foreground underline-offset-4 hover:underline">← Torna all&apos;accesso</Link>
        </div>
      </section>
    </main>
  );
}
