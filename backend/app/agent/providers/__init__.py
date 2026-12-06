"""Provider layer: the nodes ask for a capability, the registry fans the query out to every
adapter that has it and returns canonical offers. A new MCP is one adapter in ADAPTERS.

Each provider is isolated: a provider that raises or whose calls fail adds no offers, the
others still answer, and the failure is recorded per provider in the run telemetry.
"""
import asyncio
import logging

from app.agent import telemetry
from app.agent.providers.base import Adapter, SearchQuery
from app.agent.providers.fli import Fli
from app.agent.providers.kiwi import Kiwi
from app.agent.providers.lastminute import Lastminute
from app.agent.providers.octotrip import OctoTrip
from app.agent.providers.openmeteo import OpenMeteo
from app.agent.providers.trivago import Trivago
from app.agent.search import bounded_call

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
            specs[adapter.name] = spec
    return specs


class ProviderRegistry:
    def __init__(self, mcp, adapters=ADAPTERS, only: tuple[str, ...] | None = None):
        self.mcp = mcp
        servers = getattr(mcp, "servers", None)
        self.adapters = [a for a in adapters
                         if (only is None or a.name in only)
                         and (only is not None or servers is None or a.name in servers)]

    def with_capability(self, capability: str) -> list[Adapter]:
        disabled = getattr(self.mcp, "disabled", {})
        return [a for a in self.adapters if capability in a.capabilities and a.name not in disabled]

    def _caller(self, adapter: Adapter, sem: asyncio.Semaphore):
        async def call(tool: str, args: dict) -> str:
            if tool not in adapter.tools:
                raise ToolNotAllowed(f"{adapter.name}: {tool} is not in the allowlist")
            return await bounded_call(self.mcp, f"{adapter.name}__{tool}", args, sem)
        return call

    async def search(self, capability: str, queries: list[SearchQuery]) -> list[list]:
        """For each query, the results of every provider with the capability, in registry
        order (offers for the search_* capabilities, dicts of card fields for enrich). One
        semaphore per provider bounds this node run."""
        adapters = self.with_capability(capability)
        disabled = getattr(self.mcp, "disabled", {})
        for a in self.adapters:
            if capability in a.capabilities and a.name in disabled:
                telemetry.provider_result(a.name, False, f"disabled: {disabled[a.name]}")
        sems = {a.name: asyncio.Semaphore(a.concurrency) for a in adapters}

        async def one(adapter, query):
            try:
                return await getattr(adapter, capability)(self._caller(adapter, sems[adapter.name]), query)
            except Exception as exc:
                err = f"{adapter.name}: {type(exc).__name__}: {exc}"[:300]
                log.warning("provider failed: %s", err)
                telemetry.provider_result(adapter.name, False, err)
                return {} if capability == "enrich" else []

        results = await asyncio.gather(*(one(a, q) for q in queries for a in adapters))
        n = len(adapters)
        return [results[i * n:(i + 1) * n] for i in range(len(queries))]
