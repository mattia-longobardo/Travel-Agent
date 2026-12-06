import { cn } from "@/lib/utils";
import { Logo } from "@/components/Logo";

/**
 * The wayfinding-yellow tile holding the ink plane mark — the same artwork used for the
 * app icon / favicon. Reused in the rail, the mobile header and the login lockup.
 */
export function TravelMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "grid size-8 shrink-0 place-items-center rounded-[3px] bg-sign text-primary",
        className,
      )}
    >
      <Logo className="size-5" />
    </span>
  );
}
