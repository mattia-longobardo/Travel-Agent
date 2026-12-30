"""Phoenix traces: the spans the app writes itself (chat turn, MCP tool calls). The LLM and
LangGraph spans come from the OpenInference instrumentors and are not tested here."""
import asyncio

import fakeredis.aioredis
import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from app import tracing
from app.agent import search
from app.agent.search import bounded_call
from app.agent.search_cache import SearchCache
from app.deps import get_graph
from tests.test_agent_endpoint_sse import _FakeDB, _IdleGraph, fake_events

_EXPORTER = InMemorySpanExporter()


@pytest.fixture(scope="module", autouse=True)
def provider():
    # The global provider can be set once per process: only this module adds one.
    p = TracerProvider()
    p.add_span_processor(SimpleSpanProcessor(_EXPORTER))
    trace.set_tracer_provider(p)
    yield


@pytest.fixture(autouse=True)
def spans():
    _EXPORTER.clear()
    yield _EXPORTER


def test_mcp_sdk_spans_are_muted(spans):
    from mcp.shared import _otel
    tracing._mute_mcp_sdk()
    with tracing.chat_turn(1, 2, "x"):
        with _otel.otel_span("MCP send tools/list", kind=trace.SpanKind.CLIENT):
            pass
    with _otel.otel_span("MCP send initialize", kind=trace.SpanKind.CLIENT):  # outside a turn
        pass
    assert [s.name for s in spans.get_finished_spans()] == ["chat_turn"]


def test_off_without_endpoint(monkeypatch):
    monkeypatch.delenv("PHOENIX_COLLECTOR_ENDPOINT", raising=False)
    assert tracing.setup_tracing() is False


class _Mcp:
    def __init__(self, fail=False):
        self.fail = fail

    async def call_tool(self, name, args):
        if self.fail:
            raise RuntimeError("upstream 503")
        return '[{"n": 1}]'


@pytest.mark.asyncio
async def test_mcp_call_is_a_tool_span(spans):
    search.set_search_cache(SearchCache(fakeredis.aioredis.FakeRedis(decode_responses=True), 900))
    sem = asyncio.Semaphore(1)
    assert await bounded_call(_Mcp(), "kiwi__search_flights", {"from": "MXP"}, sem) == '[{"n": 1}]'
    assert await bounded_call(_Mcp(fail=True), "kiwi__search_hotels", {"to": "TFS"}, sem) == "[]"

    ok, failed = spans.get_finished_spans()
    assert ok.attributes["openinference.span.kind"] == "TOOL"
    assert ok.attributes["tool.name"] == "kiwi__search_flights"
    assert ok.attributes["input.value"] == '{"from": "MXP"}'
    assert ok.attributes["output.value"] == '[{"n": 1}]'
    assert ok.attributes["travel.search_cache"] == "miss"
    assert failed.status.status_code == StatusCode.ERROR


@pytest.mark.asyncio
async def test_chat_turn_is_the_root_span(app_client, monkeypatch, spans):
    app = app_client._transport.app
    app.dependency_overrides[get_graph] = lambda: _IdleGraph()
    monkeypatch.setattr("app.routers.agent.run_graph_events", fake_events)
    monkeypatch.setattr("app.routers.agent.SessionLocal", lambda: _FakeDB())
    await app_client.post("/api/auth/login", json={"email": "b@x", "password": "pw"})
    cid = (await app_client.post("/api/chats", json={"title": "x"})).json()["id"]
    resp = await app_client.post(f"/api/chats/{cid}/messages", json={"content": "Canarie agosto"})
    assert resp.status_code == 200

    names = [s.name for s in spans.get_finished_spans()]
    assert names == ["chat_turn"]  # no HTTP spans from FastAPI
    turn = spans.get_finished_spans()[0]
    assert turn.parent is None
    assert turn.attributes["openinference.span.kind"] == "CHAIN"
    assert turn.attributes["session.id"] == str(cid)
    assert turn.attributes["user.id"].isdigit()
    assert turn.attributes["input.value"] == "Canarie agosto"
    assert turn.attributes["output.value"] == "Ecco le proposte."
    assert turn.status.status_code != StatusCode.ERROR
