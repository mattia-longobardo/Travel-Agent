import asyncio

import fakeredis.aioredis
import pytest

from app.agent import search, telemetry
from app.agent.search import bounded_call
from app.agent.search_cache import SearchCache, cache_key

TOOL = "lastminute__search_flights"
ARGS = {"departure": "MXP", "arrival": "TFS", "start_date": "2027-02-01", "adults": 2}


class CountingMcp:
    """Counts the real calls; each call takes `delay` and returns a numbered result."""
    def __init__(self, delay=0.0, fail=False):
        self.calls, self.delay, self.fail = 0, delay, fail

    async def call_tool(self, name, args):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("upstream 503")
        return f'[{{"n": {self.calls}}}]'


@pytest.fixture
def redis():
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    search.set_search_cache(SearchCache(r, ttl_secs=900))
    return r


def test_key_has_provider_and_tool_and_normalized_args():
    key = cache_key(TOOL, ARGS)
    assert key.startswith("search:lastminute:search_flights:")
    # Same arguments in another order, or with None values, give the same key.
    reordered = dict(reversed(list(ARGS.items())), language=None)
    assert cache_key(TOOL, reordered) == key
    assert cache_key(TOOL, {**ARGS, "adults": 3}) != key
    assert cache_key("kiwi__search_flights", ARGS) != key  # provider is part of the key


@pytest.mark.asyncio
async def test_miss_then_hit_with_ttl(redis):
    mcp, sem = CountingMcp(), asyncio.Semaphore(4)
    tok = telemetry.start_run()
    first = await bounded_call(mcp, TOOL, ARGS, sem)
    second = await bounded_call(mcp, TOOL, ARGS, sem)
    snap = telemetry.snapshot()
    telemetry.reset(tok)
    assert first == second == '[{"n": 1}]'
    assert mcp.calls == 1
    assert (snap["search_cache_hits"], snap["search_cache_misses"]) == (1, 1)
    assert [s["cache"] for s in snap["spans"] if s["kind"] == "mcp"] == ["miss", "hit"]
    assert 0 < await redis.ttl(cache_key(TOOL, ARGS)) <= 900


@pytest.mark.asyncio
async def test_expired_entry_is_searched_again(redis):
    mcp, sem = CountingMcp(), asyncio.Semaphore(4)
    await bounded_call(mcp, TOOL, ARGS, sem)
    await redis.delete(cache_key(TOOL, ARGS))  # what Redis does when the TTL ends
    assert await bounded_call(mcp, TOOL, ARGS, sem) == '[{"n": 2}]'
    assert mcp.calls == 2


@pytest.mark.asyncio
async def test_parallel_identical_calls_are_deduplicated(redis):
    mcp, sem = CountingMcp(delay=0.05), asyncio.Semaphore(4)
    tok = telemetry.start_run()
    results = await asyncio.gather(*(bounded_call(mcp, TOOL, ARGS, sem) for _ in range(5)),
                                   bounded_call(mcp, TOOL, {**ARGS, "adults": 3}, sem))
    snap = telemetry.snapshot()
    telemetry.reset(tok)
    assert mcp.calls == 2  # one per distinct argument set
    assert len(set(results[:5])) == 1
    assert (snap["search_cache_hits"], snap["search_cache_misses"]) == (4, 2)


@pytest.mark.asyncio
async def test_failure_is_not_cached_and_reaches_every_waiter(redis):
    mcp, sem = CountingMcp(delay=0.02, fail=True), asyncio.Semaphore(4)
    tok = telemetry.start_run()
    results = await asyncio.gather(*(bounded_call(mcp, TOOL, ARGS, sem) for _ in range(3)))
    failed = telemetry.mcp_unavailable()
    telemetry.reset(tok)
    assert results == ["[]", "[]", "[]"]
    assert mcp.calls == 1
    assert failed and "upstream 503" in failed
    assert await redis.get(cache_key(TOOL, ARGS)) is None
    mcp.fail = False
    assert await bounded_call(mcp, TOOL, ARGS, sem) == '[{"n": 2}]'


@pytest.mark.asyncio
async def test_cancelled_caller_does_not_cancel_the_shared_call(redis):
    mcp, sem = CountingMcp(delay=0.05), asyncio.Semaphore(4)
    leader = asyncio.create_task(bounded_call(mcp, TOOL, ARGS, sem))
    await asyncio.sleep(0)
    follower = asyncio.create_task(bounded_call(mcp, TOOL, ARGS, sem))
    await asyncio.sleep(0.01)
    leader.cancel()  # user Stop on one run
    assert await follower == '[{"n": 1}]'
    assert mcp.calls == 1


@pytest.mark.asyncio
async def test_redis_down_searches_live():
    class DownRedis:
        async def get(self, key): raise ConnectionError("redis down")
        async def set(self, *a, **k): raise ConnectionError("redis down")
    search.set_search_cache(SearchCache(DownRedis(), ttl_secs=900))
    mcp = CountingMcp()
    assert await bounded_call(mcp, TOOL, ARGS, asyncio.Semaphore(1)) == '[{"n": 1}]'
    assert await bounded_call(mcp, TOOL, ARGS, asyncio.Semaphore(1)) == '[{"n": 2}]'


@pytest.mark.asyncio
async def test_ttl_zero_disables_the_cache():
    search.set_search_cache(SearchCache(fakeredis.aioredis.FakeRedis(), ttl_secs=0))
    mcp = CountingMcp()
    await bounded_call(mcp, TOOL, ARGS, asyncio.Semaphore(1))
    await bounded_call(mcp, TOOL, ARGS, asyncio.Semaphore(1))
    assert mcp.calls == 2
