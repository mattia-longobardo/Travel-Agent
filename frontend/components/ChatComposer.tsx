"use client";
import { SendHorizontal, Square } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

export function ChatComposer({ value, onChange, onSend, disabled, sending, onStop, placeholder = "Descrivi date, budget e stile del viaggio..." }: {
  value: string; onChange: (v: string) => void; onSend: () => void; disabled: boolean;
  sending: boolean; onStop: () => void; placeholder?: string;
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) onSend();
      }}
      className="flex gap-2"
    >
      <div className="flex min-h-15 flex-1 items-center gap-2 rounded-[4px] border bg-card py-2 pl-4 pr-2 shadow-[0_6px_18px_rgb(18_20_22/0.06)] focus-within:border-foreground focus-within:ring-3 focus-within:ring-sign/60">
        <Input
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          placeholder={placeholder}
          aria-label="Messaggio all'agente"
          className="h-11 border-0 px-0 text-base shadow-none focus-visible:ring-0"
        />
        {sending ? (
          <Button
            type="button"
            onClick={onStop}
            size="icon-lg"
            variant="destructive"
            aria-label="Interrompi"
          >
            <Square aria-hidden="true" />
          </Button>
        ) : (
          <Button
            type="submit"
            disabled={disabled || !value.trim()}
            size="lg"
            className="h-11 gap-2 px-4 font-bold"
            aria-label="Cerca"
          >
            <SendHorizontal aria-hidden="true" />
            <span className="hidden sm:inline">Invia</span>
          </Button>
        )}
      </div>
    </form>
  );
}
