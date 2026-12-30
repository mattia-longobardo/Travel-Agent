"use client";
import { useLayoutEffect, useRef } from "react";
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
  const listRef = useRef<HTMLDivElement>(null);
  const barRef = useRef<HTMLSpanElement>(null);

  // One underline that slides to the active tab (globals.css .tab-indicator). It is placed
  // without a transition first, so the first paint does not slide in from the left.
  useLayoutEffect(() => {
    const list = listRef.current;
    const bar = barRef.current;
    if (!list || !bar) return;
    const place = () => {
      const tab = list.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
      if (!tab) { bar.style.width = "0px"; return; }
      bar.style.translate = `${tab.offsetLeft}px 0`;
      bar.style.width = `${tab.offsetWidth}px`;
    };
    place();
    const frame = requestAnimationFrame(() => { bar.dataset.ready = ""; });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    observer?.observe(list);
    return () => { cancelAnimationFrame(frame); observer?.disconnect(); };
  }, [selected, groups]);

  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label="Località"
      className={
        "relative flex gap-6 overflow-x-auto border-b border-board-rule text-sm font-semibold [scrollbar-width:none] " + (className ?? "")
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
              (active ? "text-white" : "text-board-muted hover:text-white")
            }
          >
            <span>{g.label}</span>
            <span className="ml-1.5 font-normal text-board-muted">{g.items.length}</span>
          </button>
        );
      })}
      <span ref={barRef} aria-hidden="true" className="tab-indicator pointer-events-none absolute bottom-0 left-0 h-0.5 bg-sign" />
    </div>
  );
}
