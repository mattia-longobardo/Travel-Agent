import os
import pytest
from app import deps
from app.agent.graph import build_graph
from tests.test_checkpointer import _AskLLM
from tests.test_chats import _login

LIVE, OLD, ORPHAN = 900001, 900002, 900003


class _Recorder:
    def __init__(self):
        self.deleted = []

    async def adelete_thread(self, thread_id):
        self.deleted.append(thread_id)


@pytest.fixture
def recorder():
    rec = _Recorder()
    deps.set_checkpointer(rec)
    yield rec
    deps.set_checkpointer(None)


async def _new_chat(c):
    return (await c.post("/api/chats", json={"title": "t"})).json()["id"]


async def test_delete_chat_forgets_its_thread(app_client, recorder):
    await _login(app_client, "bob")
    cid = await _new_chat(app_client)
    assert (await app_client.delete(f"/api/chats/{cid}")).status_code == 200
    assert recorder.deleted == [f"chat-{cid}"]


async def test_empty_trash_forgets_only_trashed_threads(app_client, recorder):
    await _login(app_client, "bob")
    await _new_chat(app_client)
    gone = await _new_chat(app_client)
    await app_client.patch(f"/api/chats/{gone}", json={"status": "trashed"})
    assert (await app_client.post("/api/chats/empty-trash")).json()["deleted"] == 1
    assert recorder.deleted == [f"chat-{gone}"]


@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_CONNINFO"),
                    reason="needs a disposable Postgres (TEST_POSTGRES_CONNINFO)")
async def test_purge_deletes_orphan_and_inactive_threads(caplog):
    from app.checkpoint_retention import purge_checkpoints
    from app.main import _postgres_checkpointer
    async with _postgres_checkpointer(os.environ["TEST_POSTGRES_CONNINFO"]) as saver:
        pool = saver.conn
        async with pool.connection() as conn:
            await conn.execute("CREATE TABLE IF NOT EXISTS chats (id integer PRIMARY KEY)")
            await conn.execute("INSERT INTO chats (id) VALUES (%s), (%s) ON CONFLICT DO NOTHING",
                               (LIVE, OLD))
        graph = build_graph(_AskLLM(), None, checkpointer=saver)
        for cid in (LIVE, OLD, ORPHAN):
            await saver.adelete_thread(f"chat-{cid}")
            await graph.ainvoke({"messages": [{"role": "user", "content": "mare a maggio"}]},
                                {"configurable": {"thread_id": f"chat-{cid}"}})
        async with pool.connection() as conn:
            await conn.execute(
                "UPDATE checkpoints SET checkpoint = jsonb_set(checkpoint, '{ts}', "
                "'\"2020-01-01T00:00:00+00:00\"') WHERE thread_id = %s", (f"chat-{OLD}",))

        with caplog.at_level("INFO", logger="uvicorn.error"):
            counts = await purge_checkpoints(pool, 90)

        async def rows(cid):
            async with pool.connection() as conn:
                cur = await conn.execute(
                    "SELECT (SELECT count(*) FROM checkpoints WHERE thread_id = %(t)s)"
                    " + (SELECT count(*) FROM checkpoint_blobs WHERE thread_id = %(t)s)"
                    " + (SELECT count(*) FROM checkpoint_writes WHERE thread_id = %(t)s) AS n",
                    {"t": f"chat-{cid}"})
                return (await cur.fetchone())["n"]

        assert await rows(LIVE) > 0
        assert await rows(OLD) == 0 and await rows(ORPHAN) == 0
        assert counts["threads"] >= 2 and counts["checkpoints"] >= 2  # other orphans may exist
        assert "checkpoint retention (90 days): deleted" in caplog.text
        # Idempotent: a second run finds nothing of ours left.
        assert (await purge_checkpoints(pool, 90))["threads"] == 0
        await saver.adelete_thread(f"chat-{LIVE}")
        async with pool.connection() as conn:
            await conn.execute("DELETE FROM chats WHERE id IN (%s, %s)", (LIVE, OLD))
