"""Bounded, fault-tolerant fan-out for MCP search calls.

Search nodes probe destinations × candidate periods × origins. Sequential calls made a
5-destination flexible-date search take minutes; a naive gather would open dozens of MCP
sessions at once. So the fan-out is parallel but bounded, and each call is individually
timed out: a hung or failing call degrades to an empty result and the rest of the search
still completes. Every outcome is recorded in the run telemetry, so a run where no MCP call
succeeded is reported as "service unavailable", not as "no offers". Results go through the
search cache (search_cache.py).
"""
import asyncio
import logging
import time

from app import tracing
from app.agent import telemetry
from app.agent.search_cache import SearchCache

CONCURRENCY = 4
CALL_TIMEOUT = 45.0  # seconds per MCP search call

log = logging.getLogger(__name__)

_cache: SearchCache | None = None


def set_search_cache(cache: SearchCache | None) -> None:
    global _cache
    _cache = cache


def get_search_cache() -> SearchCache:
    global _cache
    if _cache is None:
        from app.config import get_settings
        from app.redis_client import get_cache_redis
        _cache = SearchCache(get_cache_redis(), get_settings().search_cache_ttl_secs)
    return _cache


async def cached_call(mcp, tool: str, args: dict, sem: asyncio.Semaphore,
                      timeout: float = CALL_TIMEOUT) -> str:
    """One MCP tool call (or its cached result) under ``sem`` with a hard timeout. The outcome
    is recorded in the run telemetry; a failure raises (unwrapped from anyio's TaskGroup)."""
    async def call():
        async with sem:
            async with asyncio.timeout(timeout):
                return await mcp.call_tool(tool, args)

    t0 = time.monotonic()
    provider = tool.partition("__")[0]
    try:
        with tracing.tool_span(tool, args) as span:
            raw, outcome = await get_search_cache().get_or_call(tool, args, call)
            span.set_attribute("travel.search_cache", outcome)
            tracing.set_output(raw)
    except Exception as exc:
        while isinstance(exc, BaseExceptionGroup) and exc.exceptions:  # anyio TaskGroup wrapper
            exc = exc.exceptions[0]
        err = f"{tool}: {type(exc).__name__}: {exc}"[:300]
        log.warning("MCP call failed: %s", err)
        telemetry.mcp_result(False, err)
        telemetry.provider_result(provider, False, err)
        telemetry.span("mcp", tool, t0, ok=False, provider=provider, error=err)
        raise exc
    telemetry.mcp_result(True)
    telemetry.provider_result(provider, True)
    telemetry.cache_result(outcome)
    telemetry.span("mcp", tool, t0, cache=outcome, provider=provider)
    return raw


async def bounded_call(mcp, tool: str, args: dict, sem: asyncio.Semaphore,
                       timeout: float = CALL_TIMEOUT) -> str:
    """``cached_call`` that never raises: any failure (error, timeout, cancellation of the MCP
    layer) returns "[]" so the caller's normalizer yields zero offers."""
    try:
        return await cached_call(mcp, tool, args, sem, timeout)
    except Exception:
        return "[]"
