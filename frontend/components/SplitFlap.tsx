import { cn } from "@/lib/utils";

/**
 * A departures-board field: one split-flap cell per character, with a fixed number of
 * cells so the values of a column line up like on a real board. Numbers align to the end.
 */
export function SplitFlap({
  text,
  cells = 0,
  align = "start",
  size = 14,
  tone = "default",
  className,
}: {
  text: string;
  cells?: number;
  align?: "start" | "end";
  size?: number;
  tone?: "default" | "sign" | "muted";
  className?: string;
}) {
  const upper = text.toUpperCase();
  const len = Math.max(cells, upper.length);
  const padded = align === "end" ? upper.padStart(len) : upper.padEnd(len);
  return (
    <span
      role="text"
      aria-label={text}
      className={cn(
        "inline-flex gap-[2px] font-mono font-semibold leading-none [perspective:400px]",
        tone === "sign" ? "text-sign" : tone === "muted" ? "text-board-muted" : "text-flap-text",
        className,
      )}
      style={{ fontSize: size, "--fs": `${size}px` } as React.CSSProperties}
    >
      {[...padded].map((ch, i) => (
        <span key={i} aria-hidden="true" className="flap-cell" style={{ "--d": i } as React.CSSProperties}>
          {ch.trim()}
        </span>
      ))}
    </span>
  );
}
