"use client";
import { useEffect, useRef, useState } from "react";
import { MoreVertical } from "lucide-react";
import type { ChatGroup, ChatSummary } from "@/lib/types";

export function ChatRow({ chat, active, groups, onSelect, onArchive, onTrash, onRestore, onDeleteForever, onShare, onMove, onRename }: {
  chat: ChatSummary; active: boolean; groups: ChatGroup[];
  onSelect: (id: number) => void; onArchive: (id: number) => void; onTrash: (id: number) => void;
  onRestore: (id: number) => void; onDeleteForever: (id: number) => void;
  onShare: (id: number) => void; onMove: (id: number, gid: number | null) => void;
  onRename: (id: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function h(e: MouseEvent) { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); }
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const tooltip = "after:pointer-events-none after:absolute after:left-2 after:top-full after:z-30 after:mt-1 after:hidden after:max-w-[calc(100%-1rem)] after:break-words after:rounded-[3px] after:border after:bg-popover after:px-2 after:py-1 after:text-xs after:font-normal after:text-popover-foreground after:shadow-md after:content-[attr(data-title)] hover:after:block focus-visible:after:block";
  const item = "flex w-full items-center gap-2 rounded-[3px] px-2 py-1.5 text-left text-sm hover:bg-accent";
  return (
    <div ref={ref} className="group relative grid grid-cols-[minmax(0,1fr)_auto] items-center gap-1 rounded-[3px] py-1 pl-2 pr-1 transition-colors hover:bg-sidebar-accent data-[active=true]:bg-sidebar-accent data-[active=true]:shadow-[inset_3px_0_0_var(--sign)]" data-active={active || undefined}>
      {/* Full title as a tooltip on hover and on keyboard focus (the row truncates it). A CSS
          pseudo-element: screen readers already read the full title as the button name. */}
      <button type="button" onClick={() => onSelect(chat.id)} data-title={chat.title} className={tooltip + " min-w-0 py-1 text-left"}>
        <span className="block truncate text-sm font-semibold">{chat.title}</span>
      </button>
      <button type="button" aria-label="Azioni chat" onClick={() => setOpen((o) => !o)} className="rounded-[3px] p-1 text-muted-foreground opacity-60 hover:bg-accent hover:opacity-100 group-hover:opacity-100 focus-visible:opacity-100"><MoreVertical aria-hidden className="size-4" /></button>
      {open && (
        <div role="menu" className="absolute right-0 top-10 z-20 w-52 rounded-[4px] border bg-popover p-1 shadow-lg">
          {chat.status === "active" && <>
            <button className={item} onClick={() => { setOpen(false); onRename(chat.id); }}>Rinomina</button>
            <button className={item} onClick={() => { setOpen(false); onShare(chat.id); }}>Condividi</button>
            <button className={item} onClick={() => { setOpen(false); onArchive(chat.id); }}>Archivia</button>
            {groups.length > 0 && <>
              <div className="px-2 py-1 text-xs text-muted-foreground">Sposta nel gruppo</div>
              <button className={item} onClick={() => { setOpen(false); onMove(chat.id, null); }}>Senza gruppo</button>
              {groups.map((g) => <button key={g.id} className={item} onClick={() => { setOpen(false); onMove(chat.id, g.id); }}>{g.name}</button>)}
            </>}
            <button className={item + " text-destructive"} onClick={() => { setOpen(false); onTrash(chat.id); }}>Sposta nel cestino</button>
          </>}
          {chat.status === "archived" && <>
            <button className={item} onClick={() => { setOpen(false); onRestore(chat.id); }}>Ripristina</button>
            <button className={item + " text-destructive"} onClick={() => { setOpen(false); onTrash(chat.id); }}>Sposta nel cestino</button>
          </>}
          {chat.status === "trashed" && <>
            <button className={item} onClick={() => { setOpen(false); onRestore(chat.id); }}>Ripristina</button>
            <button className={item + " text-destructive"} onClick={() => { setOpen(false); onDeleteForever(chat.id); }}>Elimina definitivamente</button>
          </>}
        </div>
      )}
    </div>
  );
}
