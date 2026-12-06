"""Egress allowlist for stdio MCP servers that must reach only some hosts (fli: *.google.com,
Open-Meteo: *.open-meteo.com).

A small HTTP CONNECT proxy on 127.0.0.1 inside the backend process. The server subprocess gets
it as HTTPS_PROXY/HTTP_PROXY/ALL_PROXY, and the proxy opens a tunnel only to port 443 of an
allowed host; every other request gets 403. Plain HTTP (no CONNECT) is refused.

shortcut: this limits a cooperative client (curl_cffi honours the proxy variables); a process
that ignores them could still open sockets. A network-level limit needs a separate container
on an egress-filtered network; upgrade if a stdio server ever runs code we do not trust.
"""
import asyncio
import logging

log = logging.getLogger(__name__)

_HEADER_LIMIT = 8192
_proxies: dict[tuple[str, ...], tuple[asyncio.AbstractServer, str]] = {}


def host_allowed(host: str, port: str, allow: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    return port == "443" and any(host == a or host.endswith("." + a) for a in allow)


async def _pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


def _handler(allow: tuple[str, ...]):
    async def handle(reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            method, target, _ = head[:_HEADER_LIMIT].decode("latin-1").split(" ", 2)
            host, _, port = target.rpartition(":")
            if method != "CONNECT" or not host_allowed(host, port, allow):
                log.warning("egress blocked: %s %s", method, target[:100])
                writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                await writer.drain()
                writer.close()
                return
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(host, 443), 15)
        except Exception:
            writer.close()
            return
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
        await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
    return handle


async def proxy_url(allow: tuple[str, ...]) -> str:
    """URL of the running proxy for this allowlist, started on first use."""
    loop = asyncio.get_running_loop()
    current = _proxies.get(allow)
    # A proxy from another event loop (e.g. a previous test) cannot serve this one.
    if current is None or current[0].get_loop() is not loop:
        server = await asyncio.start_server(_handler(allow), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        current = (server, f"http://127.0.0.1:{port}")
        _proxies[allow] = current
    return current[1]
