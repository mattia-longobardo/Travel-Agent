import { Markdown } from "@/components/Markdown";
import { Logo } from "@/components/Logo";

export function formatStamp(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" });
}

export function MessageBubble({ role, content, createdAt }: { role: "user" | "assistant"; content: string; createdAt?: string }) {
  const isUser = role === "user";
  const stamp = formatStamp(createdAt);
  if (isUser) {
    return (
      <div className="flex min-w-0 flex-col items-end">
        <div className="max-w-[min(42.5rem,92%)] break-words rounded-[4px] border bg-card px-4 py-3 text-[15px] leading-6">
          {content}
        </div>
        {stamp && <time className="mt-1 px-1 text-xs text-muted-foreground">{stamp}</time>}
      </div>
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex items-center gap-2.5 text-sm">
        <span className="grid size-6 place-items-center rounded-[3px] bg-sign text-primary">
          <Logo className="size-4" />
        </span>
        <span className="font-bold">Agente</span>
        {stamp && <time className="text-muted-foreground">{stamp}</time>}
      </div>
      <div className="max-w-[72ch] break-words pl-[2.125rem] text-[15px] leading-6 sm:text-base sm:leading-[1.6]">
        <Markdown>{content}</Markdown>
      </div>
    </div>
  );
}
