"use client";
import { useEffect, useRef, useState } from "react";
import { Archive, BarChart3, FolderPlus, Menu, MessageSquare, MoreVertical, Plus, Share2, Trash2 } from "lucide-react";
import { SEND_ERROR, useChat } from "@/lib/useChat";
import {
  me, listChats, createChat, getChat, getMessages, patchChat, deleteChat,
  listChatGroups, createChatGroup, renameChatGroup, deleteChatGroup,
  setChatStatus, moveChatToGroup, emptyTrash,
} from "@/lib/api";
import { AgentTimeline } from "@/components/AgentTimeline";
import { QuestionChips } from "@/components/QuestionChips";
import { groupByLocation } from "@/lib/grouping";
import { briefSummary } from "@/lib/brief";
import { EmptyState } from "@/components/EmptyState";
import { ChatComposer } from "@/components/ChatComposer";
import { AccountMenu } from "@/components/AccountMenu";
import { ChatRow } from "@/components/ChatRow";
import { TravelMark } from "@/components/Brand";
import { ShareDialog } from "@/components/ShareDialog";
import { GroupDialog } from "@/components/GroupDialog";
import { NameDialog } from "@/components/NameDialog";
import { MobileDrawer } from "@/components/mobile/MobileDrawer";
import { DepartureBoard } from "@/components/DepartureBoard";
import { exportPackagesXlsx } from "@/lib/excel";
import { Button } from "@/components/ui/button";
import type { AccommodationType, BriefData, ChatGroup, ChatSummary, ChatTitleEvent, Me, QuestionEvent, ResultBatch, SearchMode, View, ChatActions } from "@/lib/types";
import { MessageBubble } from "@/components/MessageBubble";
import { OverBudgetBanner, noneWithinBudget } from "@/components/OverBudgetBanner";
import { PreviousResults } from "@/components/PreviousResults";
import { exportMarkdown } from "@/lib/exportMarkdown";

// One centred column: the conversation and the composer share its width at every viewport.
const COLUMN = "mx-auto w-full max-w-6xl";

function GroupHeader({ group, onRename, onDelete }: {
  group: ChatGroup; onRename: (g: ChatGroup) => void; onDelete: (id: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function h(e: MouseEvent) { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); }
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const item = "flex w-full items-center gap-2 rounded-[3px] px-2 py-1.5 text-left text-sm hover:bg-accent";
  return (
    <div ref={ref} className="relative mt-4 flex items-center justify-between px-2 pb-1">
      <span className="truncate text-xs font-semibold text-muted-foreground">{group.name}</span>
      <button type="button" aria-label={`Azioni gruppo ${group.name}`} onClick={() => setOpen((o) => !o)} className="rounded-[3px] p-1 text-muted-foreground hover:bg-accent">
        <MoreVertical aria-hidden className="size-4" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-8 z-20 w-44 rounded-[4px] border bg-popover p-1 shadow-lg">
          <button className={item} onClick={() => { setOpen(false); onRename(group); }}>Rinomina gruppo</button>
          <button className={item + " text-destructive"} onClick={() => { setOpen(false); onDelete(group.id); }}>Elimina gruppo</button>
        </div>
      )}
    </div>
  );
}

function ViewTab({ active, label, icon: Icon, onClick }: { active: boolean; label: string; icon: typeof Archive; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active}
      className={"flex items-center gap-3 rounded-[3px] px-2 py-2 text-sm font-semibold transition-colors " + (active ? "bg-accent text-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
      <Icon aria-hidden="true" className="size-4" /> {label}
    </button>
  );
}

function AppSidebar({ user, chats, groups, view, activeChatId, actions, onNew, onView, onNewGroup, onRenameGroup, onDeleteGroup, onEmptyTrash }: {
  user: Me | null;
  chats: ChatSummary[];
  groups: ChatGroup[];
  view: View;
  activeChatId: number | null;
  actions: ChatActions;
  onNew: () => void;
  onView: (v: View) => void;
  onNewGroup: () => void;
  onRenameGroup: (g: ChatGroup) => void;
  onDeleteGroup: (id: number) => void;
  onEmptyTrash: () => void;
}) {
  const row = (chat: ChatSummary) => (
    <ChatRow key={chat.id} chat={chat} active={chat.id === activeChatId} groups={groups}
      onSelect={actions.onSelect} onArchive={actions.onArchive} onTrash={actions.onTrash}
      onRestore={actions.onRestore} onDeleteForever={actions.onDeleteForever}
      onShare={actions.onShare} onMove={actions.onMove} onRename={actions.onRename} />
  );
  const ungrouped = chats.filter((c) => !c.chat_group_id);
  return (
    <aside className="sticky top-0 hidden h-dvh min-h-0 flex-col border-r bg-sidebar lg:flex">
      <div className="flex h-15 shrink-0 items-center gap-3 bg-primary px-5 text-base font-bold text-primary-foreground">
        <TravelMark />
        Travel Agent
      </div>
      <div className="flex min-h-0 flex-1 flex-col px-3 pt-5">
        <Button className="h-10 justify-center gap-2 font-bold" onClick={onNew}>
          <Plus data-icon="inline-start" aria-hidden="true" />
          Nuovo viaggio
        </Button>

        <div className="mt-6 flex items-center justify-between px-2">
          <h2 className="text-xs font-semibold text-muted-foreground">
            {view === "active" ? "Chat" : view === "archived" ? "Archivio" : "Cestino"}
          </h2>
          {view === "active" && (
            <Button type="button" variant="ghost" size="icon-sm" aria-label="Nuovo gruppo" onClick={onNewGroup}>
              <FolderPlus aria-hidden="true" />
            </Button>
          )}
        </div>

        {view === "trashed" && chats.length > 0 && (
          <Button type="button" variant="outline" size="sm" className="mt-3 justify-start gap-2 text-destructive" onClick={onEmptyTrash}>
            <Trash2 aria-hidden="true" className="size-4" /> Svuota cestino
          </Button>
        )}

        <nav className="mt-2 flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto pb-3">
          {chats.length === 0 && (
            <p className="px-2 py-2 text-sm text-muted-foreground">Nessuna chat qui</p>
          )}
          {view === "active" ? (
            <>
              {groups.map((g) => {
                const inGroup = chats.filter((c) => c.chat_group_id === g.id);
                return (
                  <div key={g.id}>
                    <GroupHeader group={g} onRename={onRenameGroup} onDelete={onDeleteGroup} />
                    {inGroup.length === 0
                      ? <p className="px-2 py-1 text-xs text-muted-foreground">Vuoto</p>
                      : inGroup.map(row)}
                  </div>
                );
              })}
              {groups.length > 0 && ungrouped.length > 0 && (
                <div className="mt-4 px-2 pb-1 text-xs font-semibold text-muted-foreground">Senza gruppo</div>
              )}
              {ungrouped.map(row)}
            </>
          ) : (
            chats.map(row)
          )}
        </nav>
      </div>

      <div className="flex flex-col gap-0.5 border-t px-3 py-3">
        <ViewTab active={view === "active"} label="Chat" icon={MessageSquare} onClick={() => onView("active")} />
        <ViewTab active={view === "archived"} label="Archivio" icon={Archive} onClick={() => onView("archived")} />
        <ViewTab active={view === "trashed"} label="Cestino" icon={Trash2} onClick={() => onView("trashed")} />
        {user?.is_admin && (
          <a href="/admin/analytics" className="flex items-center gap-3 rounded-[3px] px-2 py-2 text-sm font-semibold text-muted-foreground hover:bg-accent hover:text-foreground">
            <BarChart3 aria-hidden="true" className="size-4" /> Analytics
          </a>
        )}
        <AccountMenu user={user} />
      </div>
    </aside>
  );
}

function ShellHeader({ title, brief, hasActive, onMenu, onShare, onExport, onRename, onArchive, onTrash }: {
  title: string; brief: BriefData | null; hasActive: boolean; onMenu: () => void;
  onShare: () => void; onExport: () => void; onRename: () => void; onArchive: () => void; onTrash: () => void;
}) {
  const [menu, setMenu] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function h(e: MouseEvent) { if (ref.current && !ref.current.contains(e.target as Node)) setMenu(false); }
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const item = "flex w-full items-center gap-2 rounded-[3px] px-2 py-1.5 text-left text-sm hover:bg-accent";
  const summary = briefSummary(brief);
  const iconBtn = "grid size-10 place-items-center rounded-[3px] text-primary-foreground transition-colors hover:bg-white/10 disabled:opacity-40";
  return (
    <header className="sticky top-0 z-10 shrink-0 bg-primary text-primary-foreground">
      <div className="flex h-15 items-center gap-3 px-2 sm:px-4 lg:px-7">
        <button type="button" aria-label="Apri le chat" onClick={onMenu} className={iconBtn + " lg:hidden"}>
          <Menu aria-hidden="true" className="size-5" />
        </button>
        <h1 className="min-w-0 truncate text-base font-bold sm:text-lg">{title}</h1>
        {summary.length > 0 && (
          <p className="hidden min-w-0 truncate text-sm text-[#b7bcc1] xl:block">{summary.join("  ·  ")}</p>
        )}
        <div ref={ref} className="relative ml-auto flex shrink-0 items-center">
          <button type="button" className={iconBtn} aria-label="Condividi" disabled={!hasActive} onClick={onShare}>
            <Share2 aria-hidden="true" className="size-[18px]" />
          </button>
          <button type="button" className={iconBtn} aria-label="Menu" aria-haspopup="menu" aria-expanded={menu}
            disabled={!hasActive} onClick={() => setMenu((m) => !m)}>
            <MoreVertical aria-hidden="true" className="size-[18px]" />
          </button>
          {menu && (
            <div role="menu" className="absolute right-0 top-12 z-20 w-52 rounded-[4px] border bg-popover p-1 text-popover-foreground shadow-lg">
              <button className={item} onClick={() => { setMenu(false); onRename(); }}>Rinomina</button>
              <button className={item} onClick={() => { setMenu(false); onExport(); }}>Esporta in Markdown</button>
              <button className={item} onClick={() => { setMenu(false); onArchive(); }}>Archivia</button>
              <button className={item + " text-destructive"} onClick={() => { setMenu(false); onTrash(); }}>Sposta nel cestino</button>
            </div>
          )}
        </div>
      </div>
      {summary.length > 0 && (
        <p className="truncate border-t border-white/10 px-4 py-2 text-[13px] text-[#b7bcc1] xl:hidden">{summary.join("  ·  ")}</p>
      )}
    </header>
  );
}

export default function Page() {
  const [user, setUser] = useState<Me | null>(null);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [groups, setGroups] = useState<ChatGroup[]>([]);
  const [view, setView] = useState<View>("active");
  const [activeChatId, setActiveChatId] = useState<number | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [draft, setDraft] = useState("");
  const [shareTarget, setShareTarget] = useState<number | null>(null);
  const [groupDialog, setGroupDialog] = useState<{ open: boolean; mode: "create" | "rename"; id?: number; initial?: string }>({ open: false, mode: "create" });
  const [renameTarget, setRenameTarget] = useState<number | null>(null);
  // Which location's offers the departures board shows when results span more than one destination.
  const [selectedLocation, setSelectedLocation] = useState<string | null>(null);
  const [searchMode, setSearchMode] = useState<SearchMode>("flight_hotel");
  const [accommodationType, setAccommodationType] = useState<AccommodationType>("both");

  const {
    steps,
    packages,
    resultBatches,
    selectedResultBatchId,
    selectResultBatch,
    resultsStale,
    question,
    messages,
    brief,
    error,
    sending,
    send,
    cancel,
    hydrate,
    reset,
    setSending,
    setError,
  } =
    useChat(activeChatId ?? 0);
  // Id of a chat we just lazily created on first send: the hydrate effect skips it so the
  // optimistic user message + live stream aren't clobbered by re-fetching empty server state.
  const pendingNewChatRef = useRef<number | null>(null);

  async function refreshChats(v: View = view) { setChats((await listChats(v)).sort((a, b) => b.id - a.id)); }
  async function refreshGroups() { setGroups(await listChatGroups()); }

  // Bootstrap: identity + groups + chat list. With no chats we stay in a draft "new trip"
  // state (no chat is created) — the chat is created lazily on the first sent message so empty,
  // never-used chats never appear in the sidebar.
  useEffect(() => {
    (async () => {
      const [u, list, grps] = await Promise.all([me(), listChats("active"), listChatGroups()]);
      setUser(u);
      setGroups(grps);
      const sorted = [...list].sort((a, b) => b.id - a.id);
      setChats(sorted);
      if (sorted.length) {
        setActiveChatId(sorted[0].id);
      }
    })();
  }, []);

  function applyChatTitle(chatTitle: ChatTitleEvent) {
    setChats((cs) => cs.map((c) => (
      c.id === chatTitle.chat_id ? { ...c, title: chatTitle.title } : c
    )));
  }

  // Reload chats whenever the view (active/archived/trashed) changes.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const next = (await listChats(view)).sort((a, b) => b.id - a.id);
      if (!cancelled) setChats(next);
    })();
    return () => { cancelled = true; };
  }, [view]);

  // Hydrate the view from history whenever the active chat changes. If a search is still
  // running server-side (e.g. the user reloaded the page mid-search), resume it: the backend
  // run is detached from the request and persists its result, so we show the working state
  // and poll until the run clears, then render the result instead of leaving the user on an
  // idle screen that looks like the search was lost.
  useEffect(() => {
    if (!activeChatId) return;
    // Skip a chat we just created locally on first send — there is nothing to hydrate and
    // re-fetching would wipe the optimistic message and the in-flight stream.
    if (pendingNewChatRef.current === activeChatId) { pendingNewChatRef.current = null; return; }
    const id = activeChatId;
    let cancelled = false;

    // Keys in params_json that are run control, not part of the trip brief.
    const CONTROL_KEYS = new Set(["pending_question", "run_active"]);

    async function loadOnce() {
      const [chat, msgs] = await Promise.all([getChat(id), getMessages(id)]);
      if (cancelled) return chat;
      const bubbles = msgs
        .filter((m) => m.role === "user" || m.role === "assistant")
        .map((m) => ({ role: m.role as "user" | "assistant", content: m.content, created_at: m.created_at }));
      const batches: ResultBatch[] = msgs
        .filter((m) => m.role === "assistant" && (m.tool_calls_json?.ranked?.length ?? 0) > 0)
        .map((m) => ({
          id: `message-${m.id}`,
          packages: m.tool_calls_json?.ranked ?? [],
          created_at: m.created_at,
        }));
      const params = chat.params_json ?? {};
      const hasBrief = Object.keys(params).some((k) => !CONTROL_KEYS.has(k));
      const pendingQuestion = (params.pending_question as QuestionEvent | null | undefined) ?? null;
      const lastUser = msgs.findLastIndex((m) => m.role === "user");
      const lastRanked = msgs.findLastIndex((m) => m.role === "assistant" && (m.tool_calls_json?.ranked?.length ?? 0) > 0);
      hydrate({
        messages: bubbles,
        resultBatches: batches,
        resultsStale: batches.length > 0 && lastUser > lastRanked,
        brief: hasBrief ? (params as unknown as BriefData) : null,
        question: pendingQuestion,
      });
      return chat;
    }

    (async () => {
      let chat = await loadOnce();
      if (cancelled || !chat.params_json?.run_active) return;
      // A run is in progress server-side — show the working state and poll until it ends,
      // then re-hydrate to display the persisted result. Capped so a crashed/stale run
      // (marker never cleared) eventually stops polling.
      setSending(true);
      const startedAt = Date.now();
      while (!cancelled && chat.params_json?.run_active && Date.now() - startedAt < 5 * 60_000) {
        await new Promise((r) => setTimeout(r, 2500));
        if (cancelled) break;
        try { chat = await getChat(id); } catch { break; }
      }
      if (!cancelled) await loadOnce(); // final hydrate also resets `sending` to false
    })();

    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeChatId]);

  // Start a fresh trip as a draft: no chat is created until the first message is sent.
  function newTrip() {
    setView("active");
    reset();
    setActiveChatId(null);
    setDraft("");
    setSearchMode("flight_hotel");
    setAccommodationType("both");
  }

  async function handleSend(
    text: string,
    answerTo?: string,
    opts?: { generateMore?: boolean; refineText?: string },
  ): Promise<boolean> {
    // Allow an empty `text` only for the "just propose more options" action.
    if (!text.trim() && !opts?.generateMore) return false;
    let id = activeChatId;
    if (id == null) {
      // Lazy-create the chat on the first message of a draft "new trip".
      let c: ChatSummary;
      try {
        c = await createChat();
      } catch {
        setError(SEND_ERROR);
        return false;
      }
      pendingNewChatRef.current = c.id;
      setChats((cs) => [c, ...cs]);
      setActiveChatId(c.id);
      id = c.id;
    }
    const streamOpts = {
      ...(opts ?? {}),
      searchMode: brief?.search_mode ?? searchMode,
      accommodationType: brief?.accommodation_type ?? accommodationType,
      onChatTitle: applyChatTitle,
    };
    return send(text, answerTo, id, streamOpts);
  }

  const actions: ChatActions = {
    onSelect: setActiveChatId,
    onArchive: async (id) => { await setChatStatus(id, "archived"); await refreshChats(); },
    onTrash: async (id) => {
      await setChatStatus(id, "trashed");
      // Moving a chat to the trash closes it if it is the one currently open.
      if (id === activeChatId) { reset(); setActiveChatId(null); }
      await refreshChats();
    },
    onRestore: async (id) => { await setChatStatus(id, "active"); await refreshChats(); },
    onDeleteForever: async (id) => {
      await deleteChat(id);
      // Stay in the current view (the trash) and just drop the row; only close the
      // reading pane if the deleted chat was the one open in it.
      if (id === activeChatId) { reset(); setActiveChatId(null); }
      await refreshChats();
    },
    onShare: (id) => setShareTarget(id),
    onMove: async (id, gid) => { await moveChatToGroup(id, gid); await refreshChats(); },
    onRename: (id) => setRenameTarget(id),
  };

  async function submitGroup(name: string) {
    if (groupDialog.mode === "create") await createChatGroup(name);
    else if (groupDialog.id != null) await renameChatGroup(groupDialog.id, name);
    await refreshGroups();
  }
  async function removeGroup(id: number) {
    await deleteChatGroup(id);
    await Promise.all([refreshGroups(), refreshChats()]);
  }
  async function onEmptyTrash() {
    if (chats.length === 0) return;
    // If the chat open in the reading pane is one of the trashed ones being purged,
    // close it — otherwise leave the open (non-trashed) chat untouched.
    const closingActive = activeChatId !== null && chats.some((c) => c.id === activeChatId);
    await emptyTrash();
    if (closingActive) { reset(); setActiveChatId(null); }
    // Stay in the trash; it is now empty (the "Svuota cestino" button hides itself).
    await refreshChats();
  }
  async function renameChat(title: string) {
    if (renameTarget == null) return;
    const updated = await patchChat(renameTarget, { title });
    setChats((cs) => cs.map((c) => (c.id === updated.id ? { ...c, title: updated.title } : c)));
  }

  const activeChat = chats.find((c) => c.id === activeChatId);
  const renameChat_ = chats.find((c) => c.id === renameTarget);
  const empty = messages.length === 0 && !sending;

  const locationGroups = groupByLocation(packages);
  const effectiveSearchMode = brief?.search_mode ?? searchMode;
  const effectiveAccommodationType = brief?.accommodation_type ?? accommodationType;
  const resultTitle = effectiveSearchMode === "flight_only"
    ? "Voli"
    : effectiveSearchMode === "hotel_only"
      ? "Alloggi"
      : "Partenze";
  const composerPlaceholder = effectiveSearchMode === "flight_only"
    ? "Descrivi destinazione, date e budget del volo..."
    : effectiveSearchMode === "hotel_only"
      ? "Descrivi destinazione, date e budget del soggiorno..."
      : "Descrivi date, budget e stile del viaggio...";
  const title = activeChat?.title ?? "Nuovo viaggio";

  return (
    <main className="grid min-h-dvh bg-background text-foreground lg:grid-cols-[16rem_minmax(0,1fr)]">
      <AppSidebar
        user={user}
        chats={chats}
        groups={groups}
        view={view}
        activeChatId={activeChatId}
        actions={actions}
        onNew={newTrip}
        onView={setView}
        onNewGroup={() => setGroupDialog({ open: true, mode: "create" })}
        onRenameGroup={(g) => setGroupDialog({ open: true, mode: "rename", id: g.id, initial: g.name })}
        onDeleteGroup={removeGroup}
        onEmptyTrash={onEmptyTrash}
      />
      <MobileDrawer
        open={drawer}
        onClose={() => setDrawer(false)}
        user={user}
        chats={chats}
        groups={groups}
        view={view}
        activeChatId={activeChatId}
        actions={actions}
        onNew={newTrip}
        onView={setView}
        onEmptyTrash={onEmptyTrash}
      />
      <section className="flex min-h-dvh min-w-0 flex-col">
        <ShellHeader
          title={title}
          brief={brief}
          hasActive={activeChatId !== null}
          onMenu={() => setDrawer(true)}
          onShare={() => activeChatId !== null && setShareTarget(activeChatId)}
          onExport={() => exportMarkdown(activeChat?.title ?? "viaggio", messages, packages)}
          onRename={() => activeChatId !== null && setRenameTarget(activeChatId)}
          onArchive={() => activeChatId !== null && actions.onArchive(activeChatId)}
          onTrash={() => activeChatId !== null && actions.onTrash(activeChatId)}
        />
        <div className="flex-1 px-3 py-5 sm:px-[clamp(1.5rem,3vw,3.5rem)] sm:py-8">
          <div role="log" aria-label="Conversazione" className={`${COLUMN} flex flex-col gap-6`}>
            {empty && (
              <EmptyState
                onPick={setDraft}
                mode={effectiveSearchMode}
                accommodationType={effectiveAccommodationType}
                onModeChange={setSearchMode}
                onAccommodationTypeChange={setAccommodationType}
              />
            )}
            {messages.map((m, i) => (
              <MessageBubble key={`${m.role}-${i}`} role={m.role} content={m.content} createdAt={m.created_at} />
            ))}
            {sending && <AgentTimeline steps={steps} />}
            {!resultsStale && noneWithinBudget(packages) && <OverBudgetBanner />}
            {packages.length > 0 && (
              <PreviousResults key={messages.length} stale={resultsStale} count={packages.length}>
              <DepartureBoard
                title={resultTitle}
                packages={packages}
                groups={locationGroups}
                selectedLocation={selectedLocation}
                onSelectLocation={setSelectedLocation}
                resultBatches={resultBatches}
                selectedResultBatchId={selectedResultBatchId}
                onSelectResultBatch={selectResultBatch}
                onExport={() => void exportPackagesXlsx(activeChat?.title ?? "viaggio", packages)}
              />
              </PreviousResults>
            )}
            {question && (
              <QuestionChips
                q={question}
                onAnswer={(v, opts) => handleSend(String(v), question.id, opts)}
              />
            )}
            {error && (
              <div role="alert" className="rounded-[4px] border border-destructive/40 bg-card px-4 py-3 text-sm text-destructive">
                {error}
              </div>
            )}
          </div>
        </div>
        <div className="sticky bottom-0 bg-gradient-to-t from-background from-75% to-background/0 px-3 pb-3 pt-3 sm:px-[clamp(1.5rem,3vw,3.5rem)] sm:pb-5">
          <div className={COLUMN}>
            <ChatComposer
              value={draft}
              onChange={setDraft}
              onSend={async () => {
                const t = draft;
                setDraft("");
                // Not sent: give the text back so a retry does not mean typing it again.
                if (!(await handleSend(t))) setDraft((d) => d || t);
              }}
              disabled={sending}
              sending={sending}
              onStop={cancel}
              placeholder={composerPlaceholder}
            />
          </div>
        </div>
      </section>
      <ShareDialog chatId={shareTarget} open={shareTarget !== null} onClose={() => setShareTarget(null)} />
      <GroupDialog
        open={groupDialog.open}
        mode={groupDialog.mode}
        initial={groupDialog.initial}
        onSubmit={submitGroup}
        onClose={() => setGroupDialog((g) => ({ ...g, open: false }))}
      />
      <NameDialog
        open={renameTarget !== null}
        title="Rinomina chat"
        placeholder="Titolo della chat"
        initial={renameChat_?.title}
        onSubmit={renameChat}
        onClose={() => setRenameTarget(null)}
      />
    </main>
  );
}
