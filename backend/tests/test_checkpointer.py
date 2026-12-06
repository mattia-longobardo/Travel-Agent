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


class _AskLLM:
    """Intake that always lacks the nights, so every turn stops on a question."""
    async def complete_json(self, system, user, schema=None):
        return {"date_from": "2027-05-01", "budget_per_person": 900}

    async def complete_text(self, system, user):
        return ""


async def _two_turns(saver_a, saver_b):
    config = {"configurable": {"thread_id": "chat-1"}}
    g1 = build_graph(_AskLLM(), None, checkpointer=saver_a)
    await g1.ainvoke({"messages": [{"role": "user", "content": "mare a maggio"}]}, config)
    # A new graph = a restarted backend: the state must come back from the saver.
    g2 = build_graph(_AskLLM(), None, checkpointer=saver_b)
    snap = await g2.aget_state(config)
    return snap.values


async def test_state_survives_a_new_graph_on_the_same_saver():
    saver = MemorySaver()
    values = await _two_turns(saver, saver)
    assert values["budget_per_person"] == 900
    assert values["pending_question"]["id"] == "trip_nights"


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_CONNINFO"),
                    reason="needs a disposable Postgres (TEST_POSTGRES_CONNINFO)")
async def test_postgres_state_survives_a_restart():
    from app.main import _postgres_checkpointer
    conninfo = os.environ["TEST_POSTGRES_CONNINFO"]
    async with _postgres_checkpointer(conninfo) as saver_a:
        await saver_a.adelete_thread("chat-1")
        config = {"configurable": {"thread_id": "chat-1"}}
        g1 = build_graph(_AskLLM(), None, checkpointer=saver_a)
        await g1.ainvoke({"messages": [{"role": "user", "content": "mare a maggio"}]}, config)
    async with _postgres_checkpointer(conninfo) as saver_b:  # new pool = restarted process
        values = (await build_graph(_AskLLM(), None, checkpointer=saver_b).aget_state(config)).values
        assert values["budget_per_person"] == 900
        await saver_b.adelete_thread("chat-1")
        assert not (await saver_b.aget_tuple(config))
