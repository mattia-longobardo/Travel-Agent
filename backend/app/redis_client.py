import redis.asyncio as redis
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
