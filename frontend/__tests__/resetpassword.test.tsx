import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import ResetPasswordPage from "@/app/reset-password/page";
import * as auth from "@/lib/auth";

afterEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

test("without a token asks for the e-mail and shows the same answer", async () => {
  const spy = vi.spyOn(auth, "requestPasswordReset").mockResolvedValue("ok");
  render(<ResetPasswordPage />);
  fireEvent.change(await screen.findByPlaceholderText(/email/i), { target: { value: "b@x" } });
  fireEvent.click(screen.getByRole("button", { name: /invia il link/i }));
  await waitFor(() => expect(spy).toHaveBeenCalledWith("b@x"));
  expect(await screen.findByText(/se l'email corrisponde a un account attivo/i)).toBeInTheDocument();
});

test("with a token sets the new password", async () => {
  window.history.replaceState(null, "", "/reset-password#tok123");
  const spy = vi.spyOn(auth, "confirmPasswordReset").mockResolvedValue(null);
  render(<ResetPasswordPage />);
  fireEvent.change(await screen.findByLabelText(/^nuova password/i), { target: { value: "a-long-password" } });
  fireEvent.change(screen.getByLabelText(/ripeti/i), { target: { value: "a-long-password" } });
  fireEvent.click(screen.getByRole("button", { name: /salva/i }));
  await waitFor(() => expect(spy).toHaveBeenCalledWith("tok123", "a-long-password"));
  expect(await screen.findByText(/password aggiornata/i)).toBeInTheDocument();
});

test("refuses a short password before calling the server", async () => {
  window.history.replaceState(null, "", "/reset-password#tok123");
  const spy = vi.spyOn(auth, "confirmPasswordReset");
  render(<ResetPasswordPage />);
  fireEvent.change(await screen.findByLabelText(/^nuova password/i), { target: { value: "short" } });
  fireEvent.change(screen.getByLabelText(/ripeti/i), { target: { value: "short" } });
  fireEvent.click(screen.getByRole("button", { name: /salva/i }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/almeno 12/);
  expect(spy).not.toHaveBeenCalled();
});

test("shows the server error for an expired or used link", async () => {
  window.history.replaceState(null, "", "/reset-password#old");
  vi.spyOn(auth, "confirmPasswordReset").mockResolvedValue("Link non valido o scaduto");
  render(<ResetPasswordPage />);
  fireEvent.change(await screen.findByLabelText(/^nuova password/i), { target: { value: "a-long-password" } });
  fireEvent.change(screen.getByLabelText(/ripeti/i), { target: { value: "a-long-password" } });
  fireEvent.click(screen.getByRole("button", { name: /salva/i }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/non valido o scaduto/);
});

test("a malformed link fragment falls back to the request form", async () => {
  window.history.replaceState(null, "", "/reset-password#%E0%A4%A");
  render(<ResetPasswordPage />);
  expect(await screen.findByLabelText(/email/i)).toBeInTheDocument();
});
