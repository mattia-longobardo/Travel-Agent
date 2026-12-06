"use client";
import type { LocationGroup } from "@/lib/grouping";

export function LocationSelector({
  groups,
  selected,
  onSelect,
  className,
}: {
  groups: LocationGroup[];
  selected: string;
  onSelect: (key: string) => void;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label="Località"
      className={
        "flex gap-6 overflow-x-auto border-b border-board-rule text-sm font-semibold [scrollbar-width:none] " + (className ?? "")
      }
    >
      {groups.map((g) => {
        const active = g.key === selected;
        return (
          <button
            key={g.key}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onSelect(g.key)}
            className={
              "shrink-0 whitespace-nowrap pb-3 pt-2 transition-colors " +
              (active
                ? "text-white shadow-[inset_0_-2px_0_var(--sign)]"
                : "text-board-muted hover:text-white")
            }
          >
            <span>{g.label}</span>
            <span className="ml-1.5 font-normal text-board-muted">{g.items.length}</span>
          </button>
        );
      })}
    </div>
  );
}
