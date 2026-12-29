from datetime import datetime, timedelta, timezone

import fakeredis.aioredis
import httpx
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.main import create_app
from app.models import Base, User, Group, Chat, Message, RunTelemetry
from app.security import hash_password
from app.db import get_session
from app.sessions import SessionStore
from app.deps import get_session_store


@pytest.fixture
async def seeded():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    redis = fakeredis.aioredis.FakeRedis()
    store = SessionStore(redis)

    async with sm() as s:
        g = Group(name="default"); s.add(g); await s.flush()
        admin = User(username="admin", email="a@x", password_hash=hash_password("pw"),
                     group_id=g.id, is_admin=True)
        bob = User(username="bob", email="b@x", password_hash=hash_password("pw"), group_id=g.id)
        s.add(admin); s.add(bob); await s.flush()
        c1 = Chat(owner_id=bob.id, title="Tenerife")
        c2 = Chat(owner_id=admin.id, title="Roma")
        s.add(c1); s.add(c2); await s.flush()
        s.add(Message(chat_id=c1.id, role="user", content="ciao"))
        s.add(Message(chat_id=c1.id, role="assistant", content="ecco"))
        await s.flush()
        s.add(RunTelemetry(chat_id=c1.id, user_id=bob.id, node_path=["intake", "scout"],
                           prompt_tokens=10, completion_tokens=4, total_tokens=14, latency_ms=200,
                           model="gpt-5.4", ok=True))
        s.add(RunTelemetry(chat_id=c1.id, user_id=bob.id, node_path=["intake", "scout"],
                           prompt_tokens=20, completion_tokens=6, total_tokens=26, latency_ms=400,
                           model="gpt-x", ok=True))
        s.add(RunTelemetry(chat_id=c2.id, user_id=admin.id, node_path=["intake"],
                           prompt_tokens=5, completion_tokens=5, total_tokens=10, latency_ms=600,
                           model="gpt-x", ok=False, error="boom"))
        await s.commit()
        ids = {"bob": bob.id, "c1": c1.id, "c2": c2.id}

    app = create_app()
    async def _get_session():
        async with sm() as ses:
            yield ses
    app.dependency_overrides[get_session] = _get_session
    app.dependency_overrides[get_session_store] = lambda: store
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://t") as c:
        c._ids = ids
        c._sessionmaker = sm
        yield c
    await redis.aclose()
    await engine.dispose()


async def _login(c, email):
    return await c.post("/api/auth/login", json={"email": email, "password": "pw"})


@pytest.mark.asyncio
async def test_costs_totals_and_days(seeded):
    await _login(seeded, "a@x")
    r = await seeded.get("/api/admin/costs")
    assert r.status_code == 200
    d = r.json()
    assert d["runs"] == 3
    assert (d["prompt_tokens"], d["completion_tokens"], d["total_tokens"]) == (35, 15, 50)
    assert d["estimated_cost_usd"] == 0.000085  # only gpt-5.4 is priced
    assert d["has_unpriced"] is True
    assert len(d["by_day"]) == 30
    assert sum(day["runs"] for day in d["by_day"]) == 3
    assert sum(day["estimated_cost_usd"] for day in d["by_day"]) == pytest.approx(0.000085)


@pytest.mark.asyncio
async def test_costs_range(seeded):
    await _login(seeded, "a@x")
    week = (await seeded.get("/api/admin/costs?range=7d")).json()
    assert len(week["by_day"]) == 7 and week["runs"] == 3
    async with seeded._sessionmaker() as s:
        s.add(RunTelemetry(chat_id=seeded._ids["c1"], user_id=seeded._ids["bob"], node_path=[],
                           prompt_tokens=1, completion_tokens=1, total_tokens=2, model="gpt-5.4",
                           ok=True, created_at=datetime.now(timezone.utc) - timedelta(days=40)))
        await s.commit()
    assert (await seeded.get("/api/admin/costs?range=30d")).json()["runs"] == 3
    assert (await seeded.get("/api/admin/costs?range=all")).json()["runs"] == 4


@pytest.mark.asyncio
async def test_costs_user_filter(seeded):
    await _login(seeded, "a@x")
    bob = seeded._ids["bob"]
    d = (await seeded.get(f"/api/admin/costs?range=all&user_id={bob}")).json()
    assert d["runs"] == 2 and d["total_tokens"] == 40
    assert sum(m["runs"] for m in d["models"]) == 2


@pytest.mark.asyncio
async def test_costs_per_model(seeded):
    await _login(seeded, "a@x")
    models = (await seeded.get("/api/admin/costs")).json()["models"]
    unpriced = next(m for m in models if m["model"] == "gpt-x")
    assert unpriced["runs"] == 2 and unpriced["cost_usd"] is None
    priced = next(m for m in models if m["model"] == "gpt-5.4")
    assert priced["runs"] == 1 and priced["cost_usd"] == pytest.approx(0.000085)
    assert priced["cost_per_run_usd"] == pytest.approx(0.000085)


@pytest.mark.asyncio
async def test_cost_uses_the_model_of_each_call(seeded):
    """A run that called the main and the fast model prices each model's tokens at its own rate."""
    from app.pricing import run_cost_usd
    usage = {"gpt-5.4": {"prompt_tokens": 1_000_000, "completion_tokens": 0},
             "gpt-5.6-luna": {"prompt_tokens": 1_000_000, "completion_tokens": 0}}
    assert run_cost_usd(usage) == pytest.approx(3.5)  # 2.50 + 1.00, not 2 x 2.50
    async with seeded._sessionmaker() as s:
        s.add(RunTelemetry(chat_id=seeded._ids["c1"], user_id=seeded._ids["bob"], node_path=["intake"],
                           prompt_tokens=2_000_000, completion_tokens=0, total_tokens=2_000_000,
                           latency_ms=100, model="gpt-5.4", usage_by_model=usage,
                           cost_usd=run_cost_usd(usage), ok=True))
        await s.commit()
    await _login(seeded, "a@x")
    d = (await seeded.get("/api/admin/costs")).json()
    main = next(i for i in d["models"] if i["model"] == "gpt-5.4")
    fast = next(i for i in d["models"] if i["model"] == "gpt-5.6-luna")
    assert main["runs"] == 2 and main["prompt_tokens"] == 1_000_010
    assert fast["runs"] == 1 and fast["cost_usd"] == pytest.approx(1.0)
    assert d["estimated_cost_usd"] == pytest.approx(3.5 + 0.000085)
    assert sum(day["estimated_cost_usd"] for day in d["by_day"]) == pytest.approx(3.5 + 0.000085)


@pytest.mark.asyncio
async def test_unpriced_model_in_a_run_marks_cost_partial(seeded):
    from app.pricing import run_cost_usd
    usage = {"gpt-5.4": {"prompt_tokens": 10, "completion_tokens": 0},
             "unknown-model": {"prompt_tokens": 10, "completion_tokens": 0}}
    assert run_cost_usd(usage) is None
    async with seeded._sessionmaker() as s:
        await s.execute(delete(RunTelemetry))  # drop the seeded gpt-x runs: only this run is left
        s.add(RunTelemetry(chat_id=seeded._ids["c2"], user_id=seeded._ids["bob"], node_path=["intake"],
                           prompt_tokens=20, completion_tokens=0, total_tokens=20, latency_ms=1,
                           model="gpt-5.4", usage_by_model=usage, cost_usd=None, ok=True))
        await s.commit()
    await _login(seeded, "a@x")
    d = (await seeded.get("/api/admin/costs?range=all")).json()
    assert d["runs"] == 1 and d["has_unpriced"] is True


@pytest.mark.asyncio
async def test_cost_owners(seeded):
    await _login(seeded, "a@x")
    owners = (await seeded.get("/api/admin/costs/owners")).json()
    assert sorted(o["username"] for o in owners) == ["admin", "bob"]


@pytest.mark.asyncio
async def test_costs_admin_only(seeded):
    await _login(seeded, "b@x")
    assert (await seeded.get("/api/admin/costs")).status_code == 403
    assert (await seeded.get("/api/admin/costs/owners")).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["overview", "paths", "models", "chats", "errors", "owners"])
async def test_analytics_routes_are_gone(seeded, path):
    await _login(seeded, "a@x")
    assert (await seeded.get(f"/api/admin/analytics/{path}")).status_code == 404
