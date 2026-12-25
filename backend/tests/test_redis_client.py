"""Sliding-window rate limit: no burst across a window boundary, keys expire, Redis errors propagate."""
import fakeredis
import fakeredis.aioredis
import pytest
import redis

from app import redis_client
from app.redis_client import over_rate


@pytest.fixture
def clock(monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(redis_client.time, "time", lambda: now[0])
    return now


async def test_over_rate_counts_past_the_limit_and_frees_slots_as_they_age(clock):
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    assert [await over_rate(r, "k", 2, 60) for _ in range(3)] == [False, False, True]
    clock[0] += 59
    assert await over_rate(r, "k", 2, 60) is True  # both accepted calls are still in the window
    clock[0] += 2
    assert await over_rate(r, "k", 2, 60) is False


async def test_no_burst_across_the_end_of_a_fixed_window(clock):
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    clock[0] += 599  # end of a fixed window
    assert sum([not await over_rate(r, "k", 30, 600) for _ in range(30)]) == 30
    clock[0] += 2  # a fixed window would reset here
    assert sum([not await over_rate(r, "k", 30, 600) for _ in range(30)]) == 0


async def test_rejected_calls_do_not_extend_the_block(clock):
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await over_rate(r, "k", 1, 60)
    for _ in range(5):
        clock[0] += 10
        assert await over_rate(r, "k", 1, 60) is True
    clock[0] += 11
    assert await over_rate(r, "k", 1, 60) is False


async def test_key_expires_after_the_window_and_old_counters_are_ignored(clock):
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await r.set("k", 99)  # fixed-window counter of the previous version
    assert await over_rate(r, "k", 2, 60) is False
    assert 0 < await r.ttl("k:sw") <= 60


async def test_redis_unavailable_raises_as_before():
    server = fakeredis.FakeServer()
    server.connected = False
    r = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)
    with pytest.raises(redis.ConnectionError):
        await over_rate(r, "k", 2, 60)
