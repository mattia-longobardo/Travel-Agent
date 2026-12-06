import httpx
import pytest
from app.main import create_app

@pytest.mark.asyncio
async def test_health_ok():
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


class _Mcp:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, 0

    async def health(self):
        self.calls += 1
        if self.fail:
            raise ConnectionError("403")
        return ["lastminute__search_flights"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail,code,status", [(False, 200, "ok"), (True, 503, "unavailable")])
async def test_health_mcp(monkeypatch, fail, code, status):
    mcp = _Mcp(fail)
    monkeypatch.setattr("app.main.get_mcp", lambda: mcp)
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/api/health/mcp")
        await c.get("/api/health/mcp")
    assert r.status_code == code
    assert r.json()["status"] == status
    assert mcp.calls == 1  # second probe served from the cache


class _ListMcp:
    def __init__(self, fail):
        self.fail, self.listed = fail, 0

    async def list_openai_tools(self):
        self.listed += 1
        if self.fail:
            raise ConnectionError("403")
        return [{"function": {"name": "lastminute__search_flights"}}]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_mcp_readiness_lists_tools_and_never_blocks_startup(monkeypatch, caplog, fail):
    from app.main import _mcp_readiness
    mcp = _ListMcp(fail)
    monkeypatch.setattr("app.main.get_mcp", lambda: mcp)
    await _mcp_readiness()  # must not raise even when the MCP is down
    assert mcp.listed == 1
    assert ("not ready" in caplog.text) is fail
