"""Fixed-window rate limit: INCR and EXPIRE in one transaction, the TTL set once per window."""
import fakeredis.aioredis

from app.redis_client import over_rate


async def test_over_rate_sets_the_window_once_and_counts_past_the_limit():
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    assert await over_rate(r, "k", 2, 60) is False
    await r.expire("k", 30)  # a later call must not move the end of the window
    assert await over_rate(r, "k", 2, 60) is False
    assert 0 < await r.ttl("k") <= 30
    assert await over_rate(r, "k", 2, 60) is True
    await r.set("stale", 5)  # a counter left without a TTL gets one
    await over_rate(r, "stale", 2, 60)
    assert 0 < await r.ttl("stale") <= 60
