import asyncio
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
        return {"lastminute": 7}


async def _admin(c):
    await c.post("/api/auth/login", json={"email": "a@x", "password": "pw"})


@pytest.mark.asyncio
@pytest.mark.parametrize("fail,code,status", [(False, 200, "ok"), (True, 503, "unavailable")])
async def test_health_mcp(monkeypatch, app_client, fail, code, status):
    mcp = _Mcp(fail)
    monkeypatch.setattr("app.main.get_mcp", lambda: mcp)
    await _admin(app_client)
    r = await app_client.get("/api/health/mcp")
    await app_client.get("/api/health/mcp")
    assert r.status_code == code
    assert r.json()["status"] == status
    assert mcp.calls == 1  # second probe served from the cache


@pytest.mark.asyncio
@pytest.mark.parametrize("providers,code,status", [
    ({"lastminute": 7, "kiwi": 1}, 200, "ok"),
    ({"lastminute": 7, "kiwi": "disabled"}, 200, "degraded"),
    ({"lastminute": "unavailable", "kiwi": "disabled"}, 503, "unavailable"),
])
async def test_health_mcp_per_provider(monkeypatch, app_client, providers, code, status):
    class Mcp:
        async def health(self):
            return providers
    monkeypatch.setattr("app.main.get_mcp", lambda: Mcp())
    await _admin(app_client)
    r = await app_client.get("/api/health/mcp")
    assert (r.status_code, r.json()["status"], r.json()["providers"]) == (code, status, providers)


@pytest.mark.asyncio
async def test_health_mcp_requires_admin(monkeypatch, app_client):
    mcp = _Mcp()
    monkeypatch.setattr("app.main.get_mcp", lambda: mcp)
    assert (await app_client.get("/api/health/mcp")).status_code == 401
    await app_client.post("/api/auth/login", json={"email": "b@x", "password": "pw"})
    assert (await app_client.get("/api/health/mcp")).status_code == 403
    assert mcp.calls == 0


class _SlowMcp(_Mcp):
    async def health(self):
        self.calls += 1
        await asyncio.sleep(0.05)
        return {"lastminute": 1}


@pytest.mark.asyncio
async def test_health_mcp_single_flight(monkeypatch, app_client):
    mcp = _SlowMcp()
    monkeypatch.setattr("app.main.get_mcp", lambda: mcp)
    await _admin(app_client)
    rs = await asyncio.gather(*(app_client.get("/api/health/mcp") for _ in range(20)))
    assert all(r.status_code == 200 for r in rs)
    assert mcp.calls == 1  # concurrent probes wait for the one refresh and read the cache


class _ListMcp:
    def __init__(self, fail):
        self.fail, self.listed = fail, 0

    async def list_tools(self):
        self.listed += 1
        if self.fail:
            raise ConnectionError("403")
        return ["lastminute__search_flights"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_mcp_readiness_lists_tools_and_never_blocks_startup(monkeypatch, caplog, fail):
    from app.main import _mcp_readiness
    mcp = _ListMcp(fail)
    monkeypatch.setattr("app.main.get_mcp", lambda: mcp)
    await _mcp_readiness()  # must not raise even when the MCP is down
    assert mcp.listed == 1
    assert ("not ready" in caplog.text) is fail
