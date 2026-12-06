import { render, screen, fireEvent } from "@testing-library/react";
import { useState } from "react";
import { ChatComposer } from "@/components/ChatComposer";

test("renders Stop while sending and calls onStop", () => {
  const onStop = vi.fn();
  render(
    <ChatComposer value="" onChange={() => {}} onSend={() => {}}
      disabled sending onStop={onStop} />,
  );
  const stop = screen.getByLabelText("Interrompi");
  fireEvent.click(stop);
  expect(onStop).toHaveBeenCalled();
  expect(screen.queryByLabelText("Cerca")).toBeNull();
});

test("renders Send when idle", () => {
  render(
    <ChatComposer value="x" onChange={() => {}} onSend={() => {}}
      disabled={false} sending={false} onStop={() => {}} />,
  );
  expect(screen.getByLabelText("Cerca")).toBeTruthy();
  expect(screen.queryByLabelText("Interrompi")).toBeNull();
});

function Controlled({ onSend, sending = false }: { onSend: (t: string) => void; sending?: boolean }) {
  const [v, setV] = useState("");
  return <ChatComposer value={v} onChange={setV} onSend={() => onSend(v)} disabled={sending}
    sending={sending} onStop={() => {}} />;
}

test("Invia is disabled only while the field is empty", () => {
  render(<Controlled onSend={() => {}} />);
  const send = screen.getByRole("button", { name: "Cerca" });
  expect(send).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Messaggio all'agente"), { target: { value: "   " } });
  expect(send).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Messaggio all'agente"), { target: { value: "Lisbona" } });
  expect(send).toBeEnabled();
});

test("a click on Invia sends the typed text", () => {
  const onSend = vi.fn();
  render(<Controlled onSend={onSend} />);
  fireEvent.change(screen.getByLabelText("Messaggio all'agente"), { target: { value: "Lisbona a marzo" } });
  fireEvent.click(screen.getByRole("button", { name: "Cerca" }));
  expect(onSend).toHaveBeenCalledWith("Lisbona a marzo");
});

test("Enter in the field sends the typed text", () => {
  const onSend = vi.fn();
  render(<Controlled onSend={onSend} />);
  const input = screen.getByLabelText("Messaggio all'agente");
  fireEvent.change(input, { target: { value: "Lisbona a marzo" } });
  fireEvent.submit(input.closest("form")!);
  expect(onSend).toHaveBeenCalledWith("Lisbona a marzo");
});
