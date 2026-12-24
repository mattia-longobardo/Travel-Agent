"""Registry policies (M4): per-provider concurrency, retry on transient errors, circuit
breaker, deadline, and the failures returned to the turn."""
import asyncio

import pytest

from app.agent import providers as registry_mod
from app.agent.mcp_manager import McpToolError, UnknownTool
from app.agent.nodes.flight import flight_node
from app.agent.nodes.presenter import presenter_node
from app.agent.providers import ProviderRegistry
from app.agent.providers.base import SearchQuery
from app.agent.providers.kiwi import Kiwi
from tests.test_providers import BCN, SLOT, fixture


class Slow(Kiwi):
    name = "slow"


class Flaky(Kiwi):
    name = "flaky"


class Mcp:
    """kiwi answers from the fixture; slow hangs; flaky fails ``fail`` times then answers."""

    def __init__(self, fail=0, error=ConnectionError("connection reset")):
        self.fail, self.error, self.calls = fail, error, {}

    async def call_tool(self, name, args):
        server = name.partition("__")[0]
        self.calls[server] = self.calls.get(server, 0) + 1
        if server == "slow":
            await asyncio.sleep(10)
        if server == "flaky" and self.calls[server] <= self.fail:
            raise self.error
        return fixture("kiwi", "search-flight")


@pytest.fixture(autouse=True)
def fast_policies(monkeypatch):
    monkeypatch.setattr(registry_mod, "BACKOFF", 0)
    monkeypatch.setattr(registry_mod, "PROVIDER_DEADLINE", 0.2)


QUERY = SearchQuery(dest=BCN, slots=SLOT, adults=2)


@pytest.mark.asyncio
async def test_a_slow_provider_does_not_block_the_others_and_is_reported():
    reg = ProviderRegistry(Mcp(), adapters=(Slow(), Kiwi()), only=("slow", "kiwi"))
    [[slow, kiwi]], failures = await asyncio.wait_for(reg.search("search_flights", [QUERY]), 2)
    assert slow == [] and len(kiwi) == 5
    assert failures == [{"provider": "slow", "capability": "search_flights", "kind": "timeout",
                         "message": failures[0]["message"]}]


@pytest.mark.asyncio
async def test_a_transient_error_is_retried():
    mcp = Mcp(fail=1)
    reg = ProviderRegistry(mcp, adapters=(Flaky(),), only=("flaky",))
    [[offers]], failures = await reg.search("search_flights", [QUERY])
    assert len(offers) == 5 and failures == [] and mcp.calls["flaky"] == 2


@pytest.mark.asyncio
async def test_a_permanent_error_is_not_retried_and_is_reported():
    mcp = Mcp(fail=5, error=McpToolError("flaky__search-flight: invalid argument"))
    reg = ProviderRegistry(mcp, adapters=(Flaky(),), only=("flaky",))
    [[offers]], failures = await reg.search("search_flights", [QUERY])
    assert offers == [] and mcp.calls["flaky"] == 1
    assert [(f["provider"], f["kind"]) for f in failures] == [("flaky", "error")]


@pytest.mark.asyncio
async def test_the_circuit_opens_after_repeated_failures(monkeypatch):
    monkeypatch.setattr(registry_mod, "BREAKER_THRESHOLD", 2)
    monkeypatch.setattr(registry_mod, "RETRIES", 0)
    mcp = Mcp(fail=100)
    reg = ProviderRegistry(mcp, adapters=(Flaky(),), only=("flaky",))
    for _ in range(2):
        await reg.search("search_flights", [QUERY])
    _, failures = await reg.search("search_flights", [QUERY])
    assert mcp.calls["flaky"] == 2  # the third search did not reach the provider
    assert failures[0]["kind"] == "circuit_open"
    monkeypatch.setattr(registry_mod, "BREAKER_COOLDOWN", 0)
    mcp.fail = 0
    [[offers]], failures = await reg.search("search_flights", [QUERY])
    assert len(offers) == 5 and failures == []  # the trial call closed the circuit


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [UnknownTool("flaky__search-flight"),
                                   McpToolError("flaky__search-flight: invalid argument")])
async def test_contract_errors_do_not_open_the_circuit(monkeypatch, error):
    """A tool removed upstream (lastminute's package search) must not switch off the
    provider's other tools: contract errors are reported but never counted by the breaker."""
    monkeypatch.setattr(registry_mod, "BREAKER_THRESHOLD", 2)
    mcp = Mcp(fail=5, error=error)
    reg = ProviderRegistry(mcp, adapters=(Flaky(),), only=("flaky",))
    for _ in range(5):
        _, failures = await reg.search("search_flights", [QUERY])
        assert failures[0]["kind"] == "error"
    assert mcp.calls["flaky"] == 5 and reg.breaker("flaky").opened_at is None
    [[offers]], failures = await reg.search("search_flights", [QUERY])
    assert len(offers) == 5 and failures == []


@pytest.mark.asyncio
async def test_concurrency_is_limited_per_provider_across_nodes():
    class Counting:
        live = peak = 0

        async def call_tool(self, name, args):
            Counting.live += 1
            Counting.peak = max(Counting.peak, Counting.live)
            await asyncio.sleep(0.01)
            Counting.live -= 1
            return fixture("kiwi", "search-flight")

    reg = ProviderRegistry(Counting(), adapters=(Kiwi(),), only=("kiwi",))
    queries = [SearchQuery(dest={"name": f"D{i}", "iata": f"D{i:02d}"}, slots=SLOT) for i in range(10)]
    await asyncio.gather(reg.search("search_flights", queries), reg.search("search_flights", queries))
    assert Counting.peak == Kiwi.concurrency


@pytest.mark.asyncio
async def test_the_user_is_told_which_source_is_missing():
    reg = ProviderRegistry(Mcp(), adapters=(Slow(), Kiwi()), only=("slow", "kiwi"))
    state = {"destinations": [BCN], "date_from": "2027-02-12", "date_to": "2027-02-15",
             "origin_iata": ["MXP"], "adults": 2}
    out = await flight_node(state, reg)
    assert out["flights"]["BCN"] and out["failures"][0]["provider"] == "slow"

    class Llm:
        async def complete_text(self, system, user):
            return "Ecco le proposte."

    card = {"kind": "flight_only", "destination": "Barcellona", "price_per_person": 80.0,
            "_flight_deeplink": None}
    res = await presenter_node({"ranked": [card], "failures": out["failures"]}, Llm())
    assert "voli (slow)" in res["final_message"]


@pytest.mark.asyncio
async def test_the_caller_can_set_a_shorter_deadline_per_provider(monkeypatch):
    """Enrichment passes ENRICH_TIMEOUT: a slow provider loses its own extras, not the others'."""
    monkeypatch.setattr(registry_mod, "PROVIDER_DEADLINE", 10)
    reg = ProviderRegistry(Mcp(), adapters=(Slow(), Kiwi()), only=("slow", "kiwi"))
    [[slow, kiwi]], failures = await asyncio.wait_for(
        reg.search("search_flights", [QUERY], deadline=0.2), 2)
    assert slow == [] and len(kiwi) == 5
    assert [f["kind"] for f in failures] == ["timeout"]


@pytest.mark.asyncio
async def test_direct_client_errors_do_not_open_the_shared_circuit():
    """A user's bad ids (expired or made-up search_id) must not switch lastminute off for all,
    even when the tool error repeats an id that looks like an HTTP 5xx status."""
    class Failing:
        error: Exception = McpToolError("lastminute__select_hotel: search 503 not found")

        async def call_tool(self, name, args):
            raise self.error

    mcp = Failing()
    reg = ProviderRegistry(mcp, only=("lastminute",))
    call = reg.direct("lastminute")
    for _ in range(registry_mod.BREAKER_THRESHOLD * 2):
        with pytest.raises(McpToolError):
            await call("select_hotel_options", {})
    assert reg.breaker("lastminute").allow()
    mcp.error = TimeoutError()  # an upstream failure still counts
    for _ in range(registry_mod.BREAKER_THRESHOLD):
        with pytest.raises(TimeoutError):
            await call("select_hotel_options", {})
    with pytest.raises(registry_mod.CircuitOpen):
        await call("select_hotel_options", {})
