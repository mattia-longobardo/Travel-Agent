import asyncio
import hashlib
import json
import logging
import os
import sys
import time
from contextlib import asynccontextmanager, nullcontext

log = logging.getLogger(__name__)

# The remote catalogue rarely changes; re-list it after this long so a tool rename or a
# failed start-up discovery heals without a restart, and the manifest pin is checked again.
TOOLS_TTL = 3600.0  # seconds
HEALTH_TIMEOUT = 15.0  # seconds per server for health(): one hung server hides no other

# shortcut: Cloudflare in front of mcp.lastminute.com answers 403 (challenge) to the mcp-remote,
# python-httpx and browser User-Agents but lets "node" through. A spoofed UA can stop working at
# any time; replace it with an allowlist or a token from lastminute when one is available.
MCP_USER_AGENT = "node"


class McpToolError(RuntimeError):
    """The MCP server answered a tool call with is_error=True."""


class ProviderDisabled(RuntimeError):
    """The server's tools/list does not match its pinned manifest hash: no call is sent."""


class UnknownTool(LookupError):
    """The tool is not in the index (unknown server, not listed or outside the allowlist)."""


def manifest_hash(tools) -> str:
    """sha256 of a tools/list, independent of transport framing and key order: the tools as
    JSON (protocol field names), sorted by name, sorted keys, compact."""
    dumped = sorted((t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools),
                    key=lambda t: t["name"])
    raw = json.dumps(dumped, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


SANDBOX_UID = 1001
SANDBOX_HOME = "/home/mcp"


def stdio_command(spec: dict) -> dict:
    """command/args of a stdio server; with a sandbox, the server runs as UID/GID 1001 with no
    supplementary groups (so it cannot run the sandbox again, which only GID 1000 may execute)
    and no_new_privs: it cannot read /proc/<backend pid>/environ."""
    if not spec.get("sandbox"):
        return {"command": spec["command"], "args": list(spec["args"])}
    uid = str(SANDBOX_UID)
    return {"command": spec["sandbox"],
            "args": [f"--reuid={uid}", f"--regid={uid}", "--clear-groups", "--no-new-privs",
                     "--", spec["command"], *spec["args"]]}


@asynccontextmanager
async def _default_factory(spec: dict):
    from mcp import ClientSession
    transport = spec.get("transport", "http")
    if transport == "stdio":
        from mcp import StdioServerParameters
        from mcp.client.stdio import stdio_client
        env = dict(spec.get("env") or {})
        if spec.get("egress_allow"):
            from app.agent.providers.egress import proxy_url
            env.update(dict.fromkeys(("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
                                      "ALL_PROXY", "all_proxy"),
                                     await proxy_url(tuple(spec["egress_allow"]))))
        if spec.get("sandbox"):
            env["HOME"] = SANDBOX_HOME  # the backend's HOME is not writable by UID 1001
        # The SDK passes only a minimal environment (PATH, HOME, ...) plus `env`: no secrets.
        params = StdioServerParameters(**stdio_command(spec), env=env or None)
        with open(os.devnull, "w") if spec.get("quiet") else nullcontext(sys.stderr) as errlog:
            async with stdio_client(params, errlog=errlog) as (read, write):
                async with ClientSession(read, write) as session:
                    yield session
    else:
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client
        headers = {"User-Agent": spec.get("user_agent", MCP_USER_AGENT)}
        headers.update(spec.get("headers") or {})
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
    """Shared MCP sessions for every provider server.

    Each server spec may carry:
    - ``allow``: the tool names that may be called. Other tools of the server are never
      indexed, so no code path can reach them. Without ``allow`` every tool is indexed (tests).
    - ``manifest_sha256``: the pinned hash of its tools/list (``manifest_hash``). A different
      manifest disables the server: it is logged as an error and every call raises
      ProviderDisabled until a manifest with the pinned hash is listed again. The manifest
      is listed again at most once per TOOLS_TTL (on the next call after it expires, also
      for a disabled server) and by ``health``, so the server is enabled again without a
      restart.
    - ``structured``: read the result from structuredContent instead of the text parts.
    """

    def __init__(self, servers: dict[str, dict], session_factory=_default_factory):
        self.servers = servers
        self._factory = session_factory
        self._index: dict[str, tuple[str, str]] = {}  # namespaced -> (server, tool)
        self._names: dict[str, list[str]] = {}  # server -> namespaced allowed tools
        self._listed_at: dict[str, float] = {}
        self.disabled: dict[str, str] = {}  # server -> reason
        self._conns: dict[str, _Connection] = {}
        self._lock = asyncio.Lock()
        self._list_locks: dict[str, asyncio.Lock] = {}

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

    def _check(self, server: str, tools) -> list[str]:
        """Verify the manifest pin and return the allowed namespaced tool names."""
        spec = self.servers[server]
        pinned = spec.get("manifest_sha256")
        if pinned:
            actual = manifest_hash(tools)
            if actual != pinned:
                reason = f"tools/list sha256 {actual[:16]} != pinned {pinned[:16]}"
                if self.disabled.get(server) != reason:
                    log.error("MCP provider %s DISABLED: %s (new Security Gatekeeper verdict "
                              "needed)", server, reason)
                self.disabled[server] = reason
                return []
            if server in self.disabled:
                log.warning("MCP provider %s enabled again: manifest matches the pin", server)
        self.disabled.pop(server, None)
        allow = spec.get("allow")
        listed = {t.name for t in tools}
        if allow is not None and (missing := sorted(set(allow) - listed)):
            log.warning("MCP %s: allowed tools missing from tools/list: %s", server, missing)
        return [f"{server}__{name}" for name in sorted(listed)
                if allow is None or name in allow]

    def stale(self, server: str) -> bool:
        """The server's tools/list is older than TOOLS_TTL or was never listed."""
        at = self._listed_at.get(server)
        return at is None or time.monotonic() - at >= TOOLS_TTL

    async def discover(self, server: str) -> list[str]:
        """List one server's tools, verify its manifest and index the allowed ones."""
        listed = await self._request(server, lambda s: s.list_tools())
        return self._index_tools(server, listed.tools)

    def _index_tools(self, server: str, tools) -> list[str]:
        names = self._check(server, tools)
        for ns in self._names.get(server, []):
            self._index.pop(ns, None)
        for ns in names:
            self._index[ns] = (server, ns.split("__", 1)[1])
        self._names[server], self._listed_at[server] = names, time.monotonic()
        return names

    async def list_tools(self) -> list[str]:
        """Namespaced names ("<server>__<tool>") of the allowed remote tools of every server.
        Each server's list is cached for TOOLS_TTL. A server that fails is skipped (logged) and
        retried on the next call: one provider down never hides the others."""
        async def one(server):
            if not self.stale(server):
                return self._names[server]
            try:
                return await self.discover(server)
            except Exception as exc:
                log.warning("MCP %s: tools/list failed: %s", server, type(exc).__name__)
                return []
        lists = await asyncio.gather(*(one(s) for s in self.servers))
        return [name for names in lists for name in names]

    async def health(self) -> dict[str, int | str]:
        """Live check of every server on a fresh session, bypassing the cache and the shared
        session: {server: number of allowed tools | "disabled" | "unavailable"}."""
        async def one(server, spec):
            try:
                async with asyncio.timeout(HEALTH_TIMEOUT):
                    async with self._factory(spec) as session:
                        await session.initialize()
                        listed = await session.list_tools()
            except Exception as exc:
                log.warning("MCP %s health check failed: %s", server, type(exc).__name__)
                return "unavailable"
            names = self._index_tools(server, listed.tools)
            return "disabled" if server in self.disabled else len(names)
        results = await asyncio.gather(*(one(s, spec) for s, spec in self.servers.items()))
        return dict(zip(self.servers, results))

    async def call_tool(self, name: str, arguments: dict) -> str:
        server = name.split("__", 1)[0]
        if server in self.servers and self.stale(server):
            # Never listed in this process or TTL expired: list again before the call, so a
            # changed manifest disables the server first and a matching one enables it again.
            # The lock keeps it to one tools/list per server when many calls arrive together.
            async with self._list_locks.setdefault(server, asyncio.Lock()):
                if self.stale(server):
                    await self.discover(server)
        if server in self.disabled:
            raise ProviderDisabled(f"{server}: {self.disabled[server]}")
        if name not in self._index:
            raise UnknownTool(name)
        server, tool = self._index[name]
        res = await self._request(server, lambda s: s.call_tool(tool, arguments))
        parts = [c.text for c in (getattr(res, "content", None) or [])
                 if getattr(c, "type", None) == "text"]
        if getattr(res, "is_error", False):
            raise McpToolError(f"{name}: {' '.join(parts)[:300]}")
        structured = getattr(res, "structured_content", None)
        if self.servers[server].get("structured") and structured is not None:
            return json.dumps(structured, ensure_ascii=False)
        return "\n".join(parts) if parts else "[]"
