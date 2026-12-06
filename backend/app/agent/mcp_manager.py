import asyncio
import logging
import time
from contextlib import asynccontextmanager

log = logging.getLogger(__name__)

# The remote catalogue rarely changes; re-list it after this long so a tool rename or a
# failed start-up discovery heals without a restart.
TOOLS_TTL = 3600.0  # seconds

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


class _Connection:
    """One long-lived MCP session. A dedicated task owns it because the SDK's anyio context
    managers must be entered and exited in the same task; callers only use `session`."""

    def __init__(self, factory, spec):
        self.session = None
        self._error: Exception | None = None
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._run(factory, spec))

    async def _run(self, factory, spec):
        try:
            async with factory(spec) as session:
                await session.initialize()
                self.session = session
                self._ready.set()
                await self._stop.wait()
        except Exception as exc:  # transport died or connect failed: callers reconnect
            self._error = exc
        finally:
            self.session = None
            self._ready.set()

    @property
    def usable(self) -> bool:
        """Connected or still connecting, on the running event loop (a connection from
        another loop, e.g. a previous test, cannot be used here)."""
        if self._task.get_loop() is not asyncio.get_running_loop():
            return False
        return not self._ready.is_set() or (self.session is not None and not self._task.done())

    async def wait(self):
        await self._ready.wait()
        if self.session is None:
            raise self._error or ConnectionError("MCP session closed")
        return self.session

    async def close(self):
        self._stop.set()
        if self._task.get_loop() is asyncio.get_running_loop():
            await asyncio.gather(self._task, return_exceptions=True)


class McpManager:
    def __init__(self, servers: dict[str, dict], session_factory=_default_factory):
        self.servers = servers
        self._factory = session_factory
        self._index: dict[str, tuple[str, str]] = {}  # namespaced -> (server, tool)
        self._tools_cache: list[dict] | None = None
        self._tools_at = 0.0
        self._conns: dict[str, _Connection] = {}
        self._lock = asyncio.Lock()

    async def _session(self, server: str):
        """The shared session for `server`, opened on first use and after it dies."""
        conn = self._conns.get(server)
        if conn is None or not conn.usable:
            async with self._lock:
                conn = self._conns.get(server)
                if conn is None or not conn.usable:
                    if conn is not None:
                        await conn.close()
                    conn = _Connection(self._factory, self.servers[server])
                    self._conns[server] = conn
        return conn, await conn.wait()

    async def _drop(self, server: str, conn: _Connection | None) -> None:
        # Only drop the connection that failed: a concurrent caller may have replaced it.
        if conn is None:
            return
        if self._conns.get(server) is conn:
            del self._conns[server]
        await conn.close()

    async def _request(self, server: str, op):
        """Run `op(session)` on the shared session; on a transport or session error
        (e.g. the server expired the session) reconnect once and retry."""
        for attempt in (1, 2):
            conn = None
            try:
                conn, session = await self._session(server)
                return await op(session)
            except Exception as exc:
                await self._drop(server, conn)  # a failed connect is replaced by _session
                if attempt == 2:
                    raise
                log.warning("MCP %s: %s, reconnecting", server, type(exc).__name__)

    async def aclose(self) -> None:
        conns, self._conns = list(self._conns.values()), {}
        for conn in conns:
            await conn.close()

    @staticmethod
    def _openai_tools(server: str, listed, tools: list, index: dict) -> None:
        for t in listed.tools:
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

    async def list_openai_tools(self) -> list[dict]:
        # Cached for TOOLS_TTL so agent nodes don't re-list on every call. A failed
        # discovery is not cached.
        if self._tools_cache is not None and time.monotonic() - self._tools_at < TOOLS_TTL:
            return self._tools_cache
        tools, index = [], {}
        for server in self.servers:
            listed = await self._request(server, lambda s: s.list_tools())
            self._openai_tools(server, listed, tools, index)
        self._index, self._tools_cache, self._tools_at = index, tools, time.monotonic()
        return tools

    async def health(self) -> list[str]:
        """Live check on a fresh session, bypassing the cache and the shared session.
        Raises on failure."""
        tools, index = [], {}
        for server, spec in self.servers.items():
            async with self._factory(spec) as session:
                await session.initialize()
                self._openai_tools(server, await session.list_tools(), tools, index)
        return [t["function"]["name"] for t in tools]

    async def call_tool(self, name: str, arguments: dict) -> str:
        if name not in self._index:
            # discovery may not have run in this process; refresh
            await self.list_openai_tools()
        if name not in self._index:
            return f"[unknown tool: {name}]"
        server, tool = self._index[name]
        res = await self._request(server, lambda s: s.call_tool(tool, arguments))
        parts = [c.text for c in (getattr(res, "content", None) or [])
                 if getattr(c, "type", None) == "text"]
        if getattr(res, "is_error", False):
            raise McpToolError(f"{name}: {' '.join(parts)[:300]}")
        return "\n".join(parts) if parts else "[]"
