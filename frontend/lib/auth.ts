export async function login(email: string, password: string): Promise<boolean> {
  const r = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password }),
  });
  return r.ok;
}

export async function me(): Promise<{ username: string } | null> {
  const r = await fetch("/api/auth/me", { credentials: "include" });
  return r.ok ? r.json() : null;
}

export async function logout(): Promise<void> {
  await fetch("/api/auth/logout", { method: "POST", credentials: "include" });
}

// Same answer for every e-mail: the page never tells whether an account exists.
export async function requestPasswordReset(email: string): Promise<"ok" | "rate_limited" | "error"> {
  const r = await fetch("/api/auth/password-reset/request", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  return r.ok ? "ok" : r.status === 429 ? "rate_limited" : "error";
}

export async function confirmPasswordReset(token: string, newPassword: string): Promise<string | null> {
  const r = await fetch("/api/auth/password-reset/confirm", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token, new_password: newPassword }),
  });
  if (r.ok) return null;
  const body = await r.json().catch(() => null);
  return typeof body?.detail === "string" ? body.detail : "Link non valido o scaduto";
}
