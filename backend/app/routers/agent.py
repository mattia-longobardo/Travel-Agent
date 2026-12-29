import asyncio
import json
import logging
import re
import time
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session, SessionLocal
from app.deps import get_current_user, get_graph, get_openai, thread_id
from app.chat_access import user_chat_permission
from app.config import get_settings
from app.models import Chat, Message, RunTelemetry, User
from app.chat_titles import DEFAULT_CHAT_TITLE, generate_chat_title
from app import tracing
from app.agent import telemetry
from app.agent import budget
from app.agent.budget import budget_minimum
from app.redis_client import check_rate, get_redis
from app.pricing import run_cost_usd
from app.agent.stream import pending_question, run_graph_events
from langgraph.types import Command

router = APIRouter(prefix="/api/chats", tags=["agent"])

# Detached agent runs must outlive the client connection (the user may navigate away
# mid-run). We keep a strong reference to each background task here so it isn't
# garbage-collected before it finishes; a done-callback discards it.
_BACKGROUND_RUNS: set[asyncio.Task] = set()

# Active runs keyed by chat id so POST /{id}/stop can cancel the in-flight graph task.
# Process-local: the backend runs a single uvicorn process (see entrypoint.sh).
_ACTIVE_RUNS: dict[int, asyncio.Task] = {}

# Runs cancelled because a NEWER message superseded them (not a user Stop): they are
# discarded silently — no "interrotta" bubble, and run_active stays owned by the new run.
_SUPERSEDED: set[int] = set()

log = logging.getLogger(__name__)

RUN_ERROR_MESSAGE = ("Si è verificato un errore durante la ricerca. "
                     "Riprova tra qualche minuto.")
STOPPED_MESSAGE = "🛑 Ricerca interrotta. Scrivimi pure per riprovare o modificare la richiesta."

# SSE keep-alive: the agent pipeline has long silent gaps (slow MCP calls); without a
# periodic heartbeat a proxy (Cloudflare tunnel / Traefik / Next rewrite) idle-times-out
# and cuts the stream, so the UI appears "stuck". A comment line (": ...") is ignored by
# the EventSource/SSE parser on the client.
HEARTBEAT_SECS = 15
_AUTO_TITLE_PLACEHOLDERS = {DEFAULT_CHAT_TITLE, "Nuovo viaggio", ""}

# Hard ceiling on a single agent run. Search MCP calls have their own per-call timeout, but a
# pathological run (hung LLM call, runaway link-minting) must still terminate: past this the
# run is treated like a user stop, partial output discarded, so the chat never wedges forever.
RUN_TIMEOUT_SECS = 600


async def _title_from_first_message(first_message: str) -> str:
    settings = get_settings()
    client = get_openai() if settings.openai_api_key else None
    return await generate_chat_title(first_message, client, settings.openai_model_fast,
                                     settings.openai_reasoning_effort)

class MessageIn(BaseModel):
    content: str
    coords: list[float] | None = None
    answer_to: str | None = None
    generate_more: bool = False
    refine_text: str = ""
    search_mode: Literal["flight_hotel", "hotel_only", "flight_only"] | None = None
    accommodation_type: Literal["hotel", "home", "both"] | None = None

# Answer fields that are genuinely numeric. For these we extract a number even from
# free text with currency/units ("900 a persona", "750 €", "1.500 EUR"). Other fields
# (e.g. date_from "2026-08-16", destination text) must keep their string value, so we
# never run the aggressive numeric extraction on them.
_NUMERIC_FIELDS = {"budget_per_person", "trip_nights", "adults", "min_stars"}
# First number in free text, tolerating Italian thousands ('.') and decimal (',')
# separators and embedded spaces (e.g. "1.500", "1 500", "900,50").
_NUM_IN_TEXT = re.compile(r"\d[\d.\s]*(?:,\d+)?")


def _coerce_answer(value, field=None):
    """Coerce a free-text answer into a number when the field is numeric.

    Bare numbers always coerce ("900" -> 900). For numeric fields we also extract a
    number embedded in free text with currency/units or thousands separators, so a
    custom budget like "900 a persona" becomes 900 instead of being stored verbatim
    (which previously rendered as "NaN EUR" in the brief). Non-numeric fields and text
    without a number are returned unchanged."""
    if isinstance(value, (int, float)) or not isinstance(value, str):
        return value
    s = value.strip()
    try:
        f = float(s)
        return int(f) if f.is_integer() else f
    except ValueError:
        pass
    if field == "budget_per_person" and budget_minimum(s) is not None:
        return s  # "1500+": a minimum, not a ceiling of 1500
    if field in _NUMERIC_FIELDS:
        m = _NUM_IN_TEXT.search(s)
        if m:
            token = m.group(0).strip().replace(" ", "").replace(".", "").replace(",", ".")
            try:
                f = float(token)
                return int(f) if f.is_integer() else f
            except ValueError:
                pass
        # Numeric field, no number found (e.g. "quel che serve"): treat as "no constraint".
        return None
    return value


async def _graph_input(graph, chat_id: int, body: MessageIn):
    """The graph input of this message: a resume of the question the thread waits on (ask or
    choose, with the answer), or a new turn from understand. The turn keys are reset either
    way; the chat history stays in the database (understand reads only this message)."""
    # Search form controls are explicit request data, not prose for the LLM to infer.
    prefill = {k: v for k, v in (("search_mode", body.search_mode),
                                 ("accommodation_type", body.accommodation_type)) if v is not None}
    turn = {"last_message": body.content, "final_message": "", "ranked": [], "failures": None,
            "origin_coords": tuple(body.coords) if body.coords else None}
    config = {"configurable": {"thread_id": thread_id(chat_id)}}
    if pending_question(await graph.aget_state(config)):
        answer = {"id": body.answer_to, "text": body.content,
                  "value": _coerce_answer(body.content, body.answer_to) if body.answer_to else None,
                  "generate_more": body.generate_more, "refine_text": body.refine_text.strip(),
                  **prefill}
        return Command(resume=answer, update={**turn, "prefill": prefill})
    if body.answer_to:
        # A question asked before the thread had interrupts (chat opened before this version):
        # understand applies the answer field and reads the text.
        prefill[body.answer_to] = _coerce_answer(body.content, body.answer_to)
    return {"chat_id": chat_id, **turn, "prefill": prefill}


@router.post("/{chat_id}/messages")
async def post_message(chat_id: int, body: MessageIn,
                       db: AsyncSession = Depends(get_session),
                       user: User = Depends(get_current_user),
                       graph = Depends(get_graph),
                       redis = Depends(get_redis)):
    perm = await user_chat_permission(db, chat_id, user)
    if perm is None:
        raise HTTPException(404, "Not found")
    if perm == "read":
        raise HTTPException(403, "Read-only")
    settings = get_settings()
    await check_rate(redis, f"travel:agent:{user.id}", settings.agent_rate_limit,
                     settings.agent_rate_window_secs)
    has_messages = (await db.execute(
        select(Message.id).where(Message.chat_id == chat_id).limit(1)
    )).first() is not None
    db.add(Message(chat_id=chat_id, role="user", content=body.content))
    await db.commit()
    graph_input = await _graph_input(graph, chat_id, body)

    # Mark a run as in progress up front. A client that reloads mid-search reads this flag
    # and resumes (polls until it clears) instead of seeing an idle screen and assuming the
    # search was lost. For an answered question, also clear it now so a mid-run reload does
    # not re-ask it. Persisted independently of the (possibly still-running) graph.
    owner_id = None
    async with SessionLocal() as db0:
        chat0 = await db0.get(Chat, chat_id)
        if chat0 is not None:
            owner_id = chat0.owner_id
            patch = {"run_active": True}
            if body.answer_to:
                patch["pending_question"] = None
            chat0.params_json = {**(chat0.params_json or {}), **patch}
        await db0.commit()

    queue: asyncio.Queue = asyncio.Queue()
    DONE = object()

    title_user_id = user.id

    async def generate_persist_and_emit_title():
        with tracing.session(chat_id, title_user_id):  # same Phoenix session as the turn
            title = await _title_from_first_message(body.content)
        async with SessionLocal() as db_title:
            chat = await db_title.get(Chat, chat_id)
            if chat is None:
                return
            current = (getattr(chat, "title", "") or "").strip()
            if current not in _AUTO_TITLE_PLACEHOLDERS:
                return
            chat.title = title
            await db_title.commit()
        await queue.put({"type": "chat_title", "chat_id": chat_id, "title": title})

    title_task = asyncio.create_task(generate_persist_and_emit_title()) if not has_messages else None

    # Capture request-scoped values now: the background task runs detached from the
    # request, so `user` and settings must be read before it is spawned.
    user_id = user.id
    model_name = get_settings().openai_model

    async def run_and_persist():
        """Drive the graph in a cancellable inner task and persist the outcome. The inner task
        is registered in _ACTIVE_RUNS so POST /{id}/stop can cancel it; this outer task is never
        cancelled, so its persistence in `finally` always runs cleanly."""
        acc = {"events": [], "final_message": "", "ranked": [], "brief": None, "question": None}
        tok = telemetry.start_run()
        budget.run_user_id.set(user_id)
        t0 = time.monotonic()
        err = None
        stopped = False

        async def consume():
            async for ev in run_graph_events(graph, graph_input, thread_id(chat_id)):
                acc["events"].append(ev)
                if ev["type"] == "message":
                    acc["final_message"] = ev["content"]
                elif ev["type"] == "package":
                    acc["ranked"].append(ev["data"])
                elif ev["type"] == "brief":
                    acc["brief"] = ev["data"]
                elif ev["type"] == "question":
                    acc["question"] = ev
                await queue.put(ev)

        # A second message on the same chat while a run is in flight would corrupt the shared
        # checkpoint (two writers on one thread_id) and orphan the older run in _ACTIVE_RUNS.
        # Last-writer-wins: cancel the previous run before starting this one.
        prev = _ACTIVE_RUNS.get(chat_id)
        if prev is not None and not prev.done():
            _SUPERSEDED.add(id(prev))
            prev.cancel()
        graph_task = asyncio.create_task(consume())
        _ACTIVE_RUNS[chat_id] = graph_task
        try:
            await asyncio.wait_for(graph_task, timeout=RUN_TIMEOUT_SECS)
            mcp_err = telemetry.mcp_unavailable()
            if mcp_err:
                # The presenter already told the user; record the outage so ok=false in Analytics.
                err = f"mcp_unavailable: {mcp_err}"
                log.warning("run %s: %s", chat_id, err)
        except asyncio.TimeoutError:
            err = "run_timeout"
            await queue.put({"type": "error",
                             "message": "La ricerca ha impiegato troppo tempo ed è stata "
                                        "interrotta. Riprova, magari con meno destinazioni."})
        except asyncio.CancelledError:
            stopped = True                       # POST /stop cancelled the inner task
        except Exception as exc:
            # Details (URLs, upstream payloads) stay in the log; client and telemetry get
            # only a generic message and the exception class.
            log.exception("run %s failed", chat_id)
            err = f"internal_error: {type(exc).__name__}"
            await queue.put({"type": "error", "message": RUN_ERROR_MESSAGE})
        finally:
            # Deregister only our own task: a newer run for this chat may have replaced the
            # entry already, and popping blindly would make it un-stoppable.
            if _ACTIVE_RUNS.get(chat_id) is graph_task:
                _ACTIVE_RUNS.pop(chat_id, None)
            superseded = id(graph_task) in _SUPERSEDED
            _SUPERSEDED.discard(id(graph_task))
            events = acc["events"]
            brief, question = acc["brief"], acc["question"]
            final_message, ranked = acc["final_message"], acc["ranked"]
            if stopped and superseded:
                # Replaced by a newer message on the same chat: discard silently — no
                # "interrotta" bubble, and the chat's params/run_active belong to the new
                # run. Telemetry is still recorded below (tokens were really spent).
                final_message, ranked, question = "", [], None
                err = "superseded"
            elif stopped:
                # Hard cancel: discard agent output, keep only an "interrotto" note + the
                # partial step timeline. Tell any still-connected client to finalize.
                await queue.put({"type": "stopped"})
                final_message, ranked, question = STOPPED_MESSAGE, [], None
                err = "stopped_by_user"
            latency_ms = int((time.monotonic() - t0) * 1000)
            node_path: list[str] = []
            for ev in events:
                if ev.get("type") == "agent_step" and ev.get("status") == "running":
                    agent = ev.get("agent")
                    if agent and (not node_path or node_path[-1] != agent):
                        node_path.append(agent)
            tracing.set_output(final_message or question or "",
                               None if stopped else err)  # a user stop is not a failure
            usage = telemetry.snapshot()
            telemetry.reset(tok)
            try:
                await _persist_run(chat_id, user_id, owner_id, model_name, superseded, stopped, brief,
                                   question, final_message, ranked, events, node_path, usage,
                                   latency_ms, err)
            except (StaleDataError, IntegrityError):
                # The chat was deleted while the run was still writing: nothing to keep.
                log.info("run %s: chat deleted during the run, result discarded", chat_id)
            if title_task is not None:
                try:
                    await title_task
                except Exception:
                    pass
            await queue.put(DONE)

    async def traced_run():
        # One Phoenix trace per turn, grouped by chat (session); no-op without Phoenix.
        with tracing.chat_turn(chat_id, user_id, body.content or body.refine_text):
            await run_and_persist()

    task = asyncio.create_task(traced_run())
    _BACKGROUND_RUNS.add(task)
    task.add_done_callback(_BACKGROUND_RUNS.discard)

    async def gen():
        # The client connection only tails the queue; it never cancels the run. On a
        # client disconnect FastAPI closes this generator, but `run_and_persist`
        # continues and persists on its own.
        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECS)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if ev is DONE:
                break
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            if ev["type"] in ("error", "stopped"):
                yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"
                break

    return StreamingResponse(gen(), media_type="text/event-stream")


async def _persist_run(chat_id, user_id, owner_id, model_name, superseded, stopped, brief, question,
                       final_message, ranked, events, node_path, usage, latency_ms, err):
    """Store the run outcome: chat params, assistant message and telemetry."""
    async with SessionLocal() as db2:
        chat = await db2.get(Chat, chat_id)
        if chat is not None and not superseded:
            params = {**(chat.params_json or {}), "run_active": False}
            if brief is not None:
                params = {**params, **brief, "pending_question": question}
            elif stopped:
                params = {**params, "pending_question": None}
            chat.params_json = params
        msg_id = None
        if final_message or ranked:
            m = Message(chat_id=chat_id, role="assistant", content=final_message,
                        tool_calls_json={"events": events, "ranked": ranked})
            db2.add(m); await db2.flush(); msg_id = m.id
        try:
            db2.add(RunTelemetry(
                chat_id=chat_id, user_id=user_id, owner_id=owner_id, message_id=msg_id,
                node_path=node_path,
                prompt_tokens=usage["prompt_tokens"], completion_tokens=usage["completion_tokens"],
                total_tokens=usage["total_tokens"], latency_ms=latency_ms,
                model=model_name, usage_by_model=usage["by_model"],
                cached_tokens=usage["cached_tokens"], spans=usage["spans"],
                search_cache_hits=usage["search_cache_hits"],
                search_cache_misses=usage["search_cache_misses"],
                cost_usd=run_cost_usd(usage["by_model"]), ok=(err is None), error=err))
        except Exception:
            pass
        await db2.commit()


@router.post("/{chat_id}/stop")
async def stop_run(chat_id: int,
                   db: AsyncSession = Depends(get_session),
                   user: User = Depends(get_current_user)):
    perm = await user_chat_permission(db, chat_id, user)
    if perm is None:
        raise HTTPException(404, "Not found")
    if perm == "read":
        raise HTTPException(403, "Read-only")
    task = _ACTIVE_RUNS.get(chat_id)
    if task is not None and not task.done():
        task.cancel()
        return {"stopped": True}
    return {"stopped": False}
