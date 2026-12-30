"use client";
import { MoreVertical } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import type { ChatGroup, ChatSummary } from "@/lib/types";

export function ChatRow({ chat, active, groups, onSelect, onArchive, onTrash, onRestore, onDeleteForever, onShare, onMove, onRename }: {
  chat: ChatSummary; active: boolean; groups: ChatGroup[];
  onSelect: (id: number) => void; onArchive: (id: number) => void; onTrash: (id: number) => void;
  onRestore: (id: number) => void; onDeleteForever: (id: number) => void;
  onShare: (id: number) => void; onMove: (id: number, gid: number | null) => void;
  onRename: (id: number) => void;
}) {
  const tooltip = "after:pointer-events-none after:absolute after:left-2 after:top-full after:z-30 after:mt-1 after:hidden after:max-w-[calc(100%-1rem)] after:break-words after:rounded-[3px] after:border after:bg-popover after:px-2 after:py-1 after:text-xs after:font-normal after:text-popover-foreground after:shadow-md after:content-[attr(data-title)] hover:after:block focus-visible:after:block";
  return (
    <div className="group relative grid grid-cols-[minmax(0,1fr)_auto] items-center gap-1 rounded-[3px] py-1 pl-2 pr-1 transition-colors hover:bg-sidebar-accent data-[active=true]:bg-sidebar-accent data-[active=true]:shadow-[inset_3px_0_0_var(--sign)]" data-active={active || undefined}>
      {/* Full title as a tooltip on hover and on keyboard focus (the row truncates it). A CSS
          pseudo-element: screen readers already read the full title as the button name. */}
      <button type="button" onClick={() => onSelect(chat.id)} data-title={chat.title} className={tooltip + " min-w-0 py-1 text-left"}>
        <span className="block truncate text-sm font-semibold">{chat.title}</span>
      </button>
      <DropdownMenu>
        <DropdownMenuTrigger aria-label="Azioni chat" className="rounded-[3px] p-1 text-muted-foreground opacity-60 hover:bg-accent hover:opacity-100 group-hover:opacity-100 focus-visible:opacity-100 data-popup-open:bg-accent data-popup-open:opacity-100"><MoreVertical aria-hidden className="size-4" /></DropdownMenuTrigger>
        <DropdownMenuContent className="w-52">
          {chat.status === "active" && <>
            <DropdownMenuItem onClick={() => onRename(chat.id)}>Rinomina</DropdownMenuItem>
            <DropdownMenuItem onClick={() => onShare(chat.id)}>Condividi</DropdownMenuItem>
            <DropdownMenuItem onClick={() => onArchive(chat.id)}>Archivia</DropdownMenuItem>
            {groups.length > 0 && (
              <DropdownMenuGroup>
                <DropdownMenuLabel>Sposta nel gruppo</DropdownMenuLabel>
                <DropdownMenuItem onClick={() => onMove(chat.id, null)}>Senza gruppo</DropdownMenuItem>
                {groups.map((g) => <DropdownMenuItem key={g.id} onClick={() => onMove(chat.id, g.id)}>{g.name}</DropdownMenuItem>)}
              </DropdownMenuGroup>
            )}
            <DropdownMenuItem variant="destructive" onClick={() => onTrash(chat.id)}>Sposta nel cestino</DropdownMenuItem>
          </>}
          {chat.status === "archived" && <>
            <DropdownMenuItem onClick={() => onRestore(chat.id)}>Ripristina</DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onClick={() => onTrash(chat.id)}>Sposta nel cestino</DropdownMenuItem>
          </>}
          {chat.status === "trashed" && <>
            <DropdownMenuItem onClick={() => onRestore(chat.id)}>Ripristina</DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onClick={() => onDeleteForever(chat.id)}>Elimina definitivamente</DropdownMenuItem>
          </>}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
