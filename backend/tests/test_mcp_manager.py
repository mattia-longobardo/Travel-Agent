import inspect
import pytest
from contextlib import asynccontextmanager
from mcp import types
from app.agent.mcp_manager import McpManager, McpToolError

# Contract: the fakes return the real mcp.types models, so an SDK rename (as in 1.x -> 2.x:
# inputSchema -> input_schema, isError -> is_error) breaks these tests instead of production.


class FakeSession:
    def __init__(self, is_error=False):
        self.is_error = is_error

    async def initialize(self):
        pass

    async def list_tools(self):
        return types.ListToolsResult(tools=[types.Tool(
            name="search_flights", description="d",
            input_schema={"type": "object", "properties": {"departure": {"type": "string"}}})])

    async def call_tool(self, name, arguments):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text='[{"type":"flight","price":10}]')],
            is_error=self.is_error)


@asynccontextmanager
async def fake_factory(spec):
    yield FakeSession()


@pytest.mark.asyncio
async def test_list_and_call_stdio_spec():
    """list_openai_tools and call_tool work with a stdio spec dict."""
    servers = {
        "lastminute": {
            "transport": "stdio",
            "command": "npx",
            "args": ["-y", "mcp-remote", "https://mcp.lastminute.com/mcp"],
        }
    }
    m = McpManager(servers, session_factory=fake_factory)
    tools = await m.list_openai_tools()
    assert tools[0]["function"]["name"] == "lastminute__search_flights"
    out = await m.call_tool("lastminute__search_flights", {"origin": "MXP"})
    assert "flight" in out


@pytest.mark.asyncio
async def test_list_openai_tools_is_cached():
    """The tool list is fetched once and cached: repeated calls must not re-open
    a session (which, for stdio, would re-spawn 'npx mcp-remote' — the latency bug)."""
    calls = {"n": 0}

    @asynccontextmanager
    async def counting_factory(spec):
        calls["n"] += 1
        yield FakeSession()

    servers = {"lastminute": {"transport": "stdio", "command": "npx",
                              "args": ["-y", "mcp-remote", "https://x"]}}
    m = McpManager(servers, session_factory=counting_factory)
    await m.list_openai_tools()
    await m.list_openai_tools()
    await m.list_openai_tools()
    assert calls["n"] == 1, "tool list must be fetched only once (cached)"


@pytest.mark.asyncio
async def test_call_tool_unknown_returns_error_string():
    """call_tool on an unknown name returns a string containing 'unknown tool'."""
    servers = {
        "lastminute": {
            "transport": "stdio",
            "command": "npx",
            "args": ["-y", "mcp-remote", "https://mcp.lastminute.com/mcp"],
        }
    }
    m = McpManager(servers, session_factory=fake_factory)
    # Intentionally do NOT call list_openai_tools first — McpManager must refresh
    # and still return the error string for a name that doesn't exist anywhere.
    result = await m.call_tool("nonexistent__tool", {"x": 1})
    assert "unknown tool" in result


@pytest.mark.asyncio
async def test_input_schema_is_exposed_as_parameters():
    m = McpManager({"lastminute": {"url": "https://x"}}, session_factory=fake_factory)
    tools = await m.list_openai_tools()
    assert tools[0]["function"]["parameters"]["properties"] == {"departure": {"type": "string"}}


@pytest.mark.asyncio
async def test_call_tool_raises_on_is_error():
    @asynccontextmanager
    async def error_factory(spec):
        yield FakeSession(is_error=True)

    m = McpManager({"lastminute": {"url": "https://x"}}, session_factory=error_factory)
    with pytest.raises(McpToolError):
        await m.call_tool("lastminute__search_flights", {})


@pytest.mark.asyncio
async def test_health_bypasses_cache():
    calls = {"n": 0}

    @asynccontextmanager
    async def counting_factory(spec):
        calls["n"] += 1
        yield FakeSession()

    m = McpManager({"lastminute": {"url": "https://x"}}, session_factory=counting_factory)
    await m.list_openai_tools()
    assert await m.health() == ["lastminute__search_flights"]
    assert calls["n"] == 2


def test_sdk_http_client_contract():
    """The HTTP factory relies on these SDK entry points and keyword arguments."""
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared._httpx_utils import create_mcp_http_client
    assert "http_client" in inspect.signature(streamable_http_client).parameters
    assert "headers" in inspect.signature(create_mcp_http_client).parameters
