import fakeredis.aioredis
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.main import create_app
from app.models import Base, User, Group, RunTelemetry
from app.security import hash_password
from app.db import get_session
from app.sessions import SessionStore
from app.deps import get_session_store, get_graph
from app.redis_client import get_redis
from app.config import get_settings


class _IdleGraph:
    """A thread with no question waiting (run_graph_events is patched)."""
    async def aget_state(self, config):
        return type("S", (), {"tasks": (), "values": {}})()


async def record_events(graph, state, thread_id):
    yield {"type": "agent_step", "agent": "intake", "status": "running", "label": "x"}
    yield {"type": "agent_step", "agent": "intake", "status": "done"}
    yield {"type": "agent_step", "agent": "scout", "status": "running", "label": "y"}
    yield {"type": "message", "content": "Ecco le proposte."}
    yield {"type": "done"}


@pytest.fixture
async def telemetry_client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    redis = fakeredis.aioredis.FakeRedis()
    store = SessionStore(redis)
    async with sm() as s:
        g = Group(name="default"); s.add(g); await s.flush()
        s.add(User(username="bob", email="b@x", password_hash=hash_password("pw"), group_id=g.id))
        await s.commit()

    app = create_app()
    async def _get_session():
        async with sm() as s:
            yield s
    app.dependency_overrides[get_session] = _get_session
    app.dependency_overrides[get_session_store] = lambda: store
    app.dependency_overrides[get_graph] = lambda: _IdleGraph()
    app.dependency_overrides[get_redis] = lambda: redis
    monkeypatch.setattr("app.routers.agent.run_graph_events", record_events)
    monkeypatch.setattr("app.routers.agent.SessionLocal", lambda: sm())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://t") as c:
        c._sm = sm
        yield c


@pytest.mark.asyncio
async def test_one_telemetry_row_per_turn(telemetry_client):
    c = telemetry_client
    await c.post("/api/auth/login", json={"email": "b@x", "password": "pw"})
    cid = (await c.post("/api/chats", json={"title": "x"})).json()["id"]
    resp = await c.post(f"/api/chats/{cid}/messages", json={"content": "Canarie agosto"})
    assert resp.status_code == 200
    async with c._sm() as db:
        rows = (await db.execute(select(RunTelemetry).where(RunTelemetry.chat_id == cid))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.node_path == ["intake", "scout"]
    assert row.ok is True
    assert row.message_id is not None


async def mcp_down_events(graph, state, thread_id):
    from app.agent import telemetry
    yield {"type": "agent_step", "agent": "flight", "status": "running", "label": "x"}
    telemetry.mcp_result(False, "lastminute__search_flights: ConnectionError: 403")
    yield {"type": "message", "content": "servizio non raggiungibile"}
    yield {"type": "done"}


@pytest.mark.asyncio
async def test_mcp_outage_marks_run_failed(telemetry_client, monkeypatch):
    c = telemetry_client
    monkeypatch.setattr("app.routers.agent.run_graph_events", mcp_down_events)
    await c.post("/api/auth/login", json={"email": "b@x", "password": "pw"})
    cid = (await c.post("/api/chats", json={"title": "x"})).json()["id"]
    await c.post(f"/api/chats/{cid}/messages", json={"content": "Canarie agosto"})
    async with c._sm() as db:
        row = (await db.execute(select(RunTelemetry).where(RunTelemetry.chat_id == cid))).scalar_one()
    assert row.ok is False
    assert row.error.startswith("mcp_unavailable: lastminute__search_flights")


async def _login(c, email):
    c.cookies.clear()
    r = await c.post("/api/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_agent_rate_limit_per_user(telemetry_client, monkeypatch):
    c = telemetry_client
    monkeypatch.setattr(get_settings(), "agent_rate_limit", 2)
    async with c._sm() as s:
        s.add(User(username="eve", email="e@x", password_hash=hash_password("pw"),
                   group_id=(await s.execute(select(Group.id))).scalar_one()))
        await s.commit()
    await _login(c, "b@x")
    cid = (await c.post("/api/chats", json={"title": "x"})).json()["id"]
    for _ in range(2):
        assert (await c.post(f"/api/chats/{cid}/messages", json={"content": "a"})).status_code == 200
    over = await c.post(f"/api/chats/{cid}/messages", json={"content": "a"})
    assert over.status_code == 429
    async with c._sm() as db:  # the refused message is not stored
        assert len((await db.execute(select(RunTelemetry))).scalars().all()) == 2
    await _login(c, "e@x")  # another user is not limited by bob's messages
    cid2 = (await c.post("/api/chats", json={"title": "y"})).json()["id"]
    assert (await c.post(f"/api/chats/{cid2}/messages", json={"content": "a"})).status_code == 200


@pytest.mark.asyncio
async def test_run_on_a_deleted_shared_chat_stays_with_the_owner(telemetry_client):
    c = telemetry_client
    async with c._sm() as s:
        gid = (await s.execute(select(Group.id))).scalar_one()
        s.add(User(username="eve", email="e@x", password_hash=hash_password("pw"), group_id=gid))
        s.add(User(username="root", email="r@x", password_hash=hash_password("pw"), group_id=gid,
                   is_admin=True))
        await s.commit()
        bob = (await s.execute(select(User.id).where(User.email == "b@x"))).scalar_one()
    await _login(c, "b@x")
    cid = (await c.post("/api/chats", json={"title": "x"})).json()["id"]
    assert (await c.post(f"/api/chats/{cid}/share",
                         json={"email": "e@x", "permission": "write"})).status_code == 200
    await _login(c, "e@x")
    assert (await c.post(f"/api/chats/{cid}/messages", json={"content": "a"})).status_code == 200
    await _login(c, "r@x")
    before = (await c.get("/api/admin/analytics/overview?range=all")).json()["total_runs"]
    assert (await c.get(f"/api/admin/analytics/overview?range=all&user_id={bob}")).json()["total_runs"] == 1
    await _login(c, "b@x")
    assert (await c.request("DELETE", f"/api/chats/{cid}")).status_code == 200
    await _login(c, "r@x")
    async with c._sm() as db:
        row = (await db.execute(select(RunTelemetry))).scalar_one()
    assert row.owner_id == bob and row.user_id != bob
    assert (await c.get("/api/admin/analytics/overview?range=all")).json()["total_runs"] == before
    assert (await c.get(f"/api/admin/analytics/overview?range=all&user_id={bob}")).json()["total_runs"] == 1
    owners = {o["username"] for o in (await c.get("/api/admin/analytics/owners")).json()}
    assert owners == {"bob"}  # only deleted chats, still in the report; eve is not an owner
