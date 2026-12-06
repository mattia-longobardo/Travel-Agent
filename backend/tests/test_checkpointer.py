import os
import pytest
from langgraph.checkpoint.memory import MemorySaver
from app import deps
from app.agent.graph import build_graph
from app.config import Settings


class _Recorder:
    def __init__(self, fail=False):
        self.deleted, self.fail = [], fail

    async def adelete_thread(self, thread_id):
        if self.fail:
            raise ConnectionError("db down")
        self.deleted.append(thread_id)


@pytest.fixture
def restore_checkpointer():
    yield
    deps.set_checkpointer(None)


async def test_forget_chats_deletes_each_thread(restore_checkpointer):
    rec = _Recorder()
    deps.set_checkpointer(rec)
    await deps.forget_chats([3, 4])
    assert rec.deleted == ["chat-3", "chat-4"]


async def test_forget_chats_is_best_effort(restore_checkpointer):
    deps.set_checkpointer(_Recorder(fail=True))
    await deps.forget_chats([1])  # must not raise: the chat delete already committed


async def test_forget_chats_without_postgres_is_a_noop():
    deps.set_checkpointer(None)
    await deps.forget_chats([1])


def test_checkpoint_conninfo_quotes_the_password():
    s = Settings(session_secret="s", admin_password="a" * 12, db_travel_password="p w'x",
                 postgres_host="db")
    from psycopg.conninfo import conninfo_to_dict
    assert conninfo_to_dict(s.checkpoint_conninfo)["password"] == "p w'x"


def _understanding(**brief):
    keys = ("date_from", "date_to", "window_from", "window_to", "nights", "adults",
            "budget_per_person", "min_stars", "search_mode", "accommodation_type",
            "accommodation_area", "destination_hint")
    return {"intent": "new_search", "specific_destination": False, "destinations": [],
            "reply": None, "brief": {**dict.fromkeys(keys), "dates_flexible": False,
                                     "children_ages": [], "preferred_hotels": [],
                                     "no_flight": False, **brief}}


class _AskLLM:
    """understand that always lacks the nights, so every turn stops on a question."""
    async def complete_json(self, system, user, schema=None):
        return _understanding(date_from="2027-05-01", budget_per_person=900)

    async def complete_text(self, system, user):
        return ""


async def _two_turns(saver_a, saver_b):
    config = {"configurable": {"thread_id": "chat-1"}}
    g1 = build_graph(_AskLLM(), None, checkpointer=saver_a)
    await g1.ainvoke({"last_message": "mare a maggio"}, config)
    # A new graph = a restarted backend: the state must come back from the saver.
    g2 = build_graph(_AskLLM(), None, checkpointer=saver_b)
    snap = await g2.aget_state(config)
    return snap


async def test_state_survives_a_new_graph_on_the_same_saver():
    from app.agent.stream import pending_question
    saver = MemorySaver()
    snap = await _two_turns(saver, saver)
    assert snap.values["budget_per_person"] == 900
    # The question is an interrupt that survives the restart: the next message resumes it.
    assert pending_question(snap)["id"] == "trip_nights"
    from langgraph.types import Command
    g = build_graph(_AskLLM(), None, checkpointer=saver)
    config = {"configurable": {"thread_id": "chat-1"}}
    await g.ainvoke(Command(resume={"id": "trip_nights", "value": 7, "text": "7"}), config)
    snap = await g.aget_state(config)
    assert snap.values["trip_nights"] == 7
    assert pending_question(snap)["id"] == "min_stars"


async def test_a_checkpoint_of_the_previous_graph_starts_a_new_turn():
    """Chats opened before understand: their checkpoint has the old keys (messages, intake and
    scout fields, pending_question without an interrupt). The brief is kept, the next message
    is a new turn, the old keys are ignored."""
    from typing import TypedDict
    from langgraph.graph import END, StateGraph
    from app.agent.stream import pending_question

    class OldState(TypedDict, total=False):
        messages: list
        budget_per_person: float
        trip_nights: int
        pending_question: dict
        scout_candidates: list
        intake_failed: bool

    saver = MemorySaver()
    config = {"configurable": {"thread_id": "chat-old"}}
    old = StateGraph(OldState)
    old.add_node("intake", lambda s: {})
    old.set_entry_point("intake")
    old.add_edge("intake", END)
    await old.compile(checkpointer=saver).ainvoke({
        "messages": [{"role": "user", "content": "mare"}], "budget_per_person": 800,
        "trip_nights": 5, "pending_question": {"type": "question", "id": "date_from"},
        "scout_candidates": [{"iata": "TFS"}], "intake_failed": False}, config)

    g = build_graph(_AskLLM(), None, checkpointer=saver)
    assert pending_question(await g.aget_state(config)) is None
    await g.ainvoke({"last_message": "a maggio", "prefill": {}}, config)
    values = (await g.aget_state(config)).values
    assert values["trip_nights"] == 5 and values["budget_per_person"] == 900
    assert values["date_from"] == "2027-05-01"


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_CONNINFO"),
                    reason="needs a disposable Postgres (TEST_POSTGRES_CONNINFO)")
async def test_postgres_state_survives_a_restart():
    from app.main import _postgres_checkpointer
    conninfo = os.environ["TEST_POSTGRES_CONNINFO"]
    async with _postgres_checkpointer(conninfo) as saver_a:
        await saver_a.adelete_thread("chat-1")
        config = {"configurable": {"thread_id": "chat-1"}}
        g1 = build_graph(_AskLLM(), None, checkpointer=saver_a)
        await g1.ainvoke({"last_message": "mare a maggio"}, config)
    async with _postgres_checkpointer(conninfo) as saver_b:  # new pool = restarted process
        values = (await build_graph(_AskLLM(), None, checkpointer=saver_b).aget_state(config)).values
        assert values["budget_per_person"] == 900
        await saver_b.adelete_thread("chat-1")
        assert not (await saver_b.aget_tuple(config))
