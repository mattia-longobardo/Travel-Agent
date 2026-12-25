import redis.asyncio as redis
from fastapi import HTTPException
from app.config import get_settings

_settings = get_settings()
_pool = redis.ConnectionPool(
    host=_settings.redis_host,
    port=_settings.redis_port,
    password=_settings.redis_password or None,
    db=_settings.redis_db,
    decode_responses=True,
)

def get_redis() -> redis.Redis:
    return redis.Redis(connection_pool=_pool)


_cache_pool: redis.ConnectionPool | None = None


def get_cache_redis() -> redis.Redis:
    """Redis DB of the MCP search cache (search_cache_redis_db), separate from sessions."""
    global _cache_pool
    if _cache_pool is None:
        _cache_pool = redis.ConnectionPool(
            host=_settings.redis_host, port=_settings.redis_port,
            password=_settings.redis_password or None, db=_settings.search_cache_redis_db,
            decode_responses=True)
    return redis.Redis(connection_pool=_cache_pool)


async def over_rate(client: redis.Redis, key: str, limit: int, window: int) -> bool:
    """Fixed window per key: True for each call after ``limit`` calls in ``window`` seconds."""
    # One MULTI/EXEC: a crash between INCR and EXPIRE cannot leave a key without a TTL.
    async with client.pipeline(transaction=True) as pipe:
        count, _ = await pipe.incr(key).expire(key, window, nx=True).execute()
    return count > limit


async def check_rate(client: redis.Redis, key: str, limit: int, window: int) -> None:
    """``over_rate`` as a 429."""
    if await over_rate(client, key, limit, window):
        raise HTTPException(429, "Too many requests, retry in a minute")
