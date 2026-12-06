"""Redis cache of MCP search results, with dedup of identical calls in flight.

A follow-up turn or a flexible-date search repeats the same (provider, tool, arguments)
calls; within the TTL they are answered from Redis instead of hitting the provider again.
Identical calls that start while one is running wait for it instead of opening their own.
Only successful results are cached. Checkout and cart calls never use this cache: the
price is always checked again at checkout.
"""
import asyncio
import hashlib
import json
import logging

log = logging.getLogger(__name__)


def cache_key(tool: str, args: dict) -> str:
    """search:<provider>:<tool>:<sha256 of the arguments>. Tool names are namespaced
    "<provider>__<tool>" by McpManager. Arguments are normalized: sorted keys, None values
    dropped, compact JSON."""
    provider, _, name = tool.partition("__")
    if not name:
        provider, name = "-", tool
    norm = json.dumps({k: v for k, v in args.items() if v is not None}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False, default=str)
    return f"search:{provider}:{name}:{hashlib.sha256(norm.encode()).hexdigest()}"


class SearchCache:
    def __init__(self, redis, ttl_secs: int):
        self.redis = redis
        self.ttl = ttl_secs
        self._inflight: dict[str, asyncio.Future] = {}

    async def _get(self, key: str) -> str | None:
        try:
            raw = await self.redis.get(key)
        except Exception as exc:  # Redis down: search live, never fail the search
            log.warning("search cache read failed: %s", type(exc).__name__)
            return None
        return raw.decode() if isinstance(raw, bytes) else raw

    async def _fill(self, key: str, call) -> str:
        raw = await call()
        try:
            await self.redis.set(key, raw, ex=self.ttl)
        except Exception as exc:
            log.warning("search cache write failed: %s", type(exc).__name__)
        return raw

    def _done(self, key: str, task: asyncio.Future) -> None:
        if self._inflight.get(key) is task:
            del self._inflight[key]
        if not task.cancelled():
            task.exception()  # retrieved: no "never retrieved" warning when nobody waits

    async def get_or_call(self, tool: str, args: dict, call) -> tuple[str, str]:
        """(result, outcome): outcome is "hit", "dedup" or "miss". `call()` runs the real
        MCP call; its exceptions reach every caller waiting for it and nothing is cached."""
        if self.ttl <= 0:
            return await call(), "miss"
        key = cache_key(tool, args)
        task = self._inflight.get(key)
        if task is None:
            cached = await self._get(key)
            if cached is not None:
                return cached, "hit"
            task = self._inflight.get(key)  # another caller may have started during the read
        if task is not None:
            return await asyncio.shield(task), "dedup"
        task = asyncio.ensure_future(self._fill(key, call))
        self._inflight[key] = task
        task.add_done_callback(lambda t: self._done(key, t))
        # Shielded: a cancelled caller (user Stop) does not cancel the call for the others.
        return await asyncio.shield(task), "miss"
