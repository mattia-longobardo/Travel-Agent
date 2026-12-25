import os

# Settings has no default for these on purpose; the tests run without a .env.
os.environ.setdefault("SESSION_SECRET", "test-session-secret")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")

import fakeredis.aioredis
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.main import create_app
from app.models import Base, User, Group
from app.security import hash_password
from app.db import get_session
from app.sessions import SessionStore
from app.deps import get_session_store
from app.redis_client import get_redis

@pytest.fixture
async def app_client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)  # as app/redis_client.py
    store = SessionStore(redis)

    async with sm() as s:
        g = Group(name="default"); s.add(g); await s.flush()
        s.add(User(username="admin", email="a@x", password_hash=hash_password("pw"),
                   group_id=g.id, is_admin=True))
        s.add(User(username="bob", email="b@x", password_hash=hash_password("pw"), group_id=g.id))
        await s.commit()

    app = create_app()
    async def _get_session():
        async with sm() as s:
            yield s
    app.dependency_overrides[get_session] = _get_session
    app.dependency_overrides[get_session_store] = lambda: store
    app.dependency_overrides[get_redis] = lambda: redis
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://t") as c:
        yield c


@pytest.fixture(autouse=True)
def _no_search_cache():
    """No search cache by default: a result cached by one test must not answer another.
    tests/test_search_cache.py installs its own."""
    from app.agent import search
    from app.agent.search_cache import SearchCache
    search.set_search_cache(SearchCache(fakeredis.aioredis.FakeRedis(), ttl_secs=0))
    yield
    search.set_search_cache(None)
