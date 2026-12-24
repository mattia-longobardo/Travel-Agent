"""Provider layer: the nodes ask for a capability, the registry fans the query out to every
adapter that has it and returns canonical offers plus the providers that failed. A new MCP is
one adapter in ADAPTERS.

Policies, per provider and shared by every node of the process:
- concurrency: at most ``Adapter.concurrency`` calls in flight to one provider;
- retry with exponential backoff, only on transient errors (timeout, connection, 5xx);
- circuit breaker: after BREAKER_THRESHOLD consecutive transient failures the provider is
  skipped for BREAKER_COOLDOWN seconds, then one trial call decides. Contract errors (a tool
  removed upstream: UnknownTool, a tool error, a disabled manifest) do not count: they say
  nothing about the provider's other tools;
- deadline: one provider's search for one query ends after PROVIDER_DEADLINE seconds.

Each provider is isolated: a provider that raises, times out or whose calls fail adds no
offers, the others still answer, the failure is returned as a ProviderError (the user is told
which source is missing) and recorded per provider in the run telemetry.
"""
import asyncio
import logging
import time

import httpx
from pydantic import ValidationError

from app.agent import telemetry
from app.agent.contracts import Offer, ProviderError
from app.agent.mcp_manager import ProviderDisabled
from app.agent.providers.base import Adapter, SearchQuery
from app.agent.providers.fli import Fli
from app.agent.providers.kiwi import Kiwi
from app.agent.providers.lastminute import Lastminute
from app.agent.providers.octotrip import OctoTrip
from app.agent.providers.openmeteo import OpenMeteo
from app.agent.providers.trivago import Trivago
from app.agent.search import cached_call

log = logging.getLogger(__name__)

# Registry order is the order offers are concatenated: lastminute first.
ADAPTERS: tuple[Adapter, ...] = (Lastminute(), Kiwi(), Fli(), Trivago(), OpenMeteo(), OctoTrip())
CAPABILITIES = ("search_flights", "search_stays", "search_packages", "enrich", "checkout")


class ToolNotAllowed(PermissionError):
    """A code path asked for a tool outside the adapter's allowlist."""


def server_specs(settings, adapters=ADAPTERS) -> dict[str, dict]:
    """McpManager specs of the enabled providers (MCP_PROVIDERS), with allowlist and pin."""
    enabled = {p.strip() for p in settings.mcp_providers.split(",") if p.strip()}
    specs = {}
    for adapter in adapters:
        if adapter.name in enabled and (spec := adapter.spec(settings)) is not None:
            if spec.get("transport") == "stdio" and settings.mcp_stdio_sandbox:
                spec["sandbox"] = settings.mcp_stdio_sandbox
            specs[adapter.name] = spec
    return specs


RETRIES = 1  # extra attempts after a transient failure
BACKOFF = 0.5  # seconds before the first retry, doubled each time
BREAKER_THRESHOLD = 5  # consecutive failed calls that open the circuit
BREAKER_COOLDOWN = 60.0  # seconds the circuit stays open before a trial call
PROVIDER_DEADLINE = 75.0  # seconds for one provider's search of one query (incl. retries)


class CircuitOpen(RuntimeError):
    """The provider failed too often recently: calls are skipped until the cooldown ends."""


def _transient(exc: BaseException) -> bool:
    """Worth a retry: timeouts, dropped connections and upstream 5xx answers. By exception
    type and HTTP status only: an McpToolError's text can repeat the client's input."""
    if isinstance(exc, (TimeoutError, ConnectionError, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return False


def _kind(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ProviderDisabled):
        return "disabled"
    if isinstance(exc, CircuitOpen):
        return "circuit_open"
    return "error"


class _Breaker:
    def __init__(self):
        self.failures = 0
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if time.monotonic() - self.opened_at < BREAKER_COOLDOWN:
            return False
        # Half-open: let this call through and keep the others out for another cooldown.
        self.opened_at = time.monotonic()
        return True

    def record(self, ok: bool) -> None:
        if ok:
            self.failures, self.opened_at = 0, None
            return
        self.failures += 1
        if self.failures >= BREAKER_THRESHOLD:
            self.opened_at = time.monotonic()


class _Outcome:
    """Calls of one provider for one query: the provider failed when no call succeeded."""

    def __init__(self):
        self.ok = 0
        self.failed = 0
        self.exc: BaseException | None = None

    def fail(self, exc: BaseException) -> None:
        self.failed += 1
        self.exc = exc


class ProviderRegistry:
    def __init__(self, mcp, adapters=ADAPTERS, only: tuple[str, ...] | None = None):
        self.mcp = mcp
        servers = getattr(mcp, "servers", None)
        self.adapters = [a for a in adapters
                         if (only is None or a.name in only)
                         and (only is not None or servers is None or a.name in servers)]
        self._breakers: dict[str, _Breaker] = {}
        self._sems: dict[tuple[int, str], asyncio.Semaphore] = {}

    def _disabled(self) -> dict[str, str]:
        """Disabled providers whose manifest is not due for a new check: a stale one stays in,
        so its next call lists the manifest again and can enable it (McpManager.call_tool)."""
        disabled = getattr(self.mcp, "disabled", {})
        stale = getattr(self.mcp, "stale", None)
        return {s: r for s, r in disabled.items() if not (stale and stale(s))}

    def with_capability(self, capability: str) -> list[Adapter]:
        disabled = self._disabled()
        return [a for a in self.adapters if capability in a.capabilities and a.name not in disabled]

    def breaker(self, name: str) -> _Breaker:
        return self._breakers.setdefault(name, _Breaker())

    def _sem(self, adapter: Adapter) -> asyncio.Semaphore:
        # One semaphore per provider and event loop (tests run many loops on one registry).
        key = (id(asyncio.get_running_loop()), adapter.name)
        return self._sems.setdefault(key, asyncio.Semaphore(adapter.concurrency))

    def _caller(self, adapter: Adapter, outcome: _Outcome):
        """Cached, retried, breaker-guarded calls for the searches. A failed call returns "[]"
        (the adapter yields no offers for it) and is counted in ``outcome``."""
        breaker = self.breaker(adapter.name)

        async def call(tool: str, args: dict) -> str:
            if tool not in adapter.tools:
                raise ToolNotAllowed(f"{adapter.name}: {tool} is not in the allowlist")
            for attempt in range(RETRIES + 1):
                if not breaker.allow():
                    outcome.fail(CircuitOpen(f"{adapter.name}: circuit open"))
                    return "[]"
                try:
                    raw = await cached_call(self.mcp, f"{adapter.name}__{tool}", args,
                                            self._sem(adapter))
                except Exception as exc:
                    if not _transient(exc):
                        # Contract error (UnknownTool, McpToolError, ...): this tool only.
                        outcome.fail(exc)
                        return "[]"
                    breaker.record(False)
                    if attempt < RETRIES:
                        await asyncio.sleep(BACKOFF * 2 ** attempt)
                        continue
                    outcome.fail(exc)
                    return "[]"
                breaker.record(True)
                outcome.ok += 1
                return raw
            return "[]"  # unreachable: the last attempt returns above
        return call

    def direct(self, name: str):
        """Uncached calls to one provider's allowlisted tools, for actions on a single offer
        (details, checkout): same concurrency limit and breaker as the searches, no retry
        (create_cart is not idempotent). Errors raise. None when the provider is off.
        Only transient errors count in the breaker: a bad id from a client (an expired or
        made-up search_id) must not switch the provider off for every user."""
        adapter = next((a for a in self.adapters if a.name == name), None)
        if adapter is None:
            return None
        breaker = self.breaker(name)

        async def call(tool: str, args: dict) -> str:
            if tool not in adapter.tools:
                raise ToolNotAllowed(f"{name}: {tool} is not in the allowlist")
            if not breaker.allow():
                raise CircuitOpen(f"{name}: circuit open")
            try:
                async with self._sem(adapter):
                    raw = await self.mcp.call_tool(f"{name}__{tool}", args)
            except Exception as exc:
                if _transient(exc):
                    breaker.record(False)
                raise
            breaker.record(True)
            return raw
        return call

    async def search(self, capability: str, queries: list[SearchQuery],
                     deadline: float | None = None) -> tuple[list[list], list[dict]]:
        """For each query, the results of every provider with the capability, in registry
        order (offers for the search_* capabilities, dicts of card fields for enrich), and the
        providers that did not answer, as ProviderError dicts (one per provider).
        ``deadline``: seconds per provider and query (default PROVIDER_DEADLINE)."""
        deadline = PROVIDER_DEADLINE if deadline is None else deadline
        adapters = self.with_capability(capability)
        disabled = self._disabled()
        failures: dict[str, dict] = {}

        def failed(name: str, kind: str, message: str) -> None:
            failures.setdefault(name, ProviderError(
                provider=name, capability=capability, kind=kind, message=message[:300]).model_dump())

        for a in self.adapters:
            if capability in a.capabilities and a.name in disabled:
                telemetry.provider_result(a.name, False, f"disabled: {disabled[a.name]}")
                failed(a.name, "disabled", str(disabled[a.name]))
        empty = {} if capability == "enrich" else []

        async def one(adapter, query):
            outcome = _Outcome()
            try:
                async with asyncio.timeout(deadline):
                    result = await getattr(adapter, capability)(self._caller(adapter, outcome), query)
            except Exception as exc:
                err = f"{adapter.name}: {type(exc).__name__}: {exc}"[:300]
                log.warning("provider failed: %s", err)
                telemetry.provider_result(adapter.name, False, err)
                failed(adapter.name, _kind(exc), err)
                return empty
            if outcome.failed and not outcome.ok:
                failed(adapter.name, _kind(outcome.exc), f"{type(outcome.exc).__name__}: {outcome.exc}")
            return result if capability == "enrich" else _valid_offers(adapter.name, result)

        results = await asyncio.gather(*(one(a, q) for q in queries for a in adapters))
        n = len(adapters)
        return [results[i * n:(i + 1) * n] for i in range(len(queries))], list(failures.values())


def _valid_offers(provider: str, offers: list) -> list[dict]:
    """Offers that match the Offer contract; the others are dropped and logged."""
    out = []
    for offer in offers:
        try:
            Offer.model_validate(offer)
        except ValidationError as exc:
            log.warning("%s: invalid offer dropped (%s)", provider, str(exc)[:200])
            continue
        out.append(offer)
    return out
