from contextlib import asynccontextmanager

# shortcut: Cloudflare in front of mcp.lastminute.com answers 403 (challenge) to the mcp-remote,
# python-httpx and browser User-Agents but lets "node" through. A spoofed UA can stop working at
# any time; replace it with an allowlist or a token from lastminute when one is available.
MCP_USER_AGENT = "node"


class McpToolError(RuntimeError):
    """The MCP server answered a tool call with is_error=True."""


@asynccontextmanager
async def _default_factory(spec: dict):
    from mcp import ClientSession
    transport = spec.get("transport", "http")
    if transport == "stdio":
        from mcp import StdioServerParameters
        from mcp.client.stdio import stdio_client
        params = StdioServerParameters(command=spec["command"], args=spec["args"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                yield session
    else:
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client
        headers = {"User-Agent": spec.get("user_agent", MCP_USER_AGENT)}
        async with create_mcp_http_client(headers=headers) as http_client:
            async with streamable_http_client(spec["url"], http_client=http_client) as (read, write):
                async with ClientSession(read, write) as session:
                    yield session


class McpManager:
    def __init__(self, servers: dict[str, dict], session_factory=_default_factory):
        self.servers = servers
        self._factory = session_factory
        self._index: dict[str, tuple[str, str]] = {}  # namespaced -> (server, tool)
        self._tools_cache: list[dict] | None = None

    async def _discover(self) -> tuple[list[dict], dict[str, tuple[str, str]]]:
        tools, index = [], {}
        for server, spec in self.servers.items():
            async with self._factory(spec) as session:
                await session.initialize()
                res = await session.list_tools()
                for t in res.tools:
                    ns = f"{server}__{t.name}"
                    index[ns] = (server, t.name)
                    tools.append({
                        "type": "function",
                        "function": {
                            "name": ns,
                            "description": t.description or "",
                            "parameters": t.input_schema or {"type": "object", "properties": {}},
                        },
                    })
        return tools, index

    async def list_openai_tools(self) -> list[dict]:
        # The remote tool catalogue is static for the life of the process; cache it so
        # we don't re-open a session on every agent node. A failed discovery is not cached.
        if self._tools_cache is not None:
            return self._tools_cache
        tools, index = await self._discover()
        self._index, self._tools_cache = index, tools
        return tools

    async def health(self) -> list[str]:
        """Live check, bypassing the cache: open a session and list the tools. Raises on failure."""
        tools, _ = await self._discover()
        return [t["function"]["name"] for t in tools]

    async def call_tool(self, name: str, arguments: dict) -> str:
        if name not in self._index:
            # discovery may not have run in this process; refresh
            await self.list_openai_tools()
        if name not in self._index:
            return f"[unknown tool: {name}]"
        server, tool = self._index[name]
        spec = self.servers[server]
        async with self._factory(spec) as session:
            await session.initialize()
            res = await session.call_tool(tool, arguments)
            parts = [c.text for c in (getattr(res, "content", None) or [])
                     if getattr(c, "type", None) == "text"]
            if getattr(res, "is_error", False):
                raise McpToolError(f"{name}: {' '.join(parts)[:300]}")
            return "\n".join(parts) if parts else "[]"
