"""Bounded, fault-tolerant fan-out for MCP search calls.

Search nodes probe destinations × candidate periods × origins. Sequential calls made a
5-destination flexible-date search take minutes; a naive gather would open dozens of MCP
sessions at once. So the fan-out is parallel but bounded, and each call is individually
timed out: a hung or failing call degrades to an empty result and the rest of the search
still completes. Every outcome is recorded in the run telemetry, so a run where no MCP call
succeeded is reported as "service unavailable", not as "no offers".
"""
import asyncio
import logging

from app.agent import telemetry

CONCURRENCY = 4
CALL_TIMEOUT = 45.0  # seconds per MCP search call

log = logging.getLogger(__name__)


async def bounded_call(mcp, tool: str, args: dict, sem: asyncio.Semaphore,
                       timeout: float = CALL_TIMEOUT) -> str:
    """One MCP tool call under the shared semaphore with a hard timeout.
    Any failure (error, timeout, cancellation of the MCP layer) returns "[]" so the
    caller's normalizer yields zero offers instead of crashing the node."""
    try:
        async with sem:
            async with asyncio.timeout(timeout):
                raw = await mcp.call_tool(tool, args)
    except Exception as exc:
        while isinstance(exc, BaseExceptionGroup) and exc.exceptions:  # anyio TaskGroup wrapper
            exc = exc.exceptions[0]
        err = f"{tool}: {type(exc).__name__}: {exc}"[:300]
        log.warning("MCP call failed: %s", err)
        telemetry.mcp_result(False, err)
        return "[]"
    telemetry.mcp_result(True)
    return raw
