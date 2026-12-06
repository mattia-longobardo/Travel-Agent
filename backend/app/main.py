import asyncio
import logging
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.routers import auth, admin, chats, agent, chat_groups, me, go, properties
from app.db import SessionLocal
from app.config import get_settings
from app.deps import get_mcp
from app.bootstrap import clear_stale_run_flags, ensure_admin
from app.pricing import refresh_pricing

log = logging.getLogger(__name__)
MCP_HEALTH_TTL = 30.0  # seconds


async def _pricing_refresher():
    # refresh_pricing no-ops while the cache is fresh, so an hourly tick just
    # retries failed fetches and picks up the daily refresh.
    while True:
        try:
            await asyncio.to_thread(refresh_pricing)
        except Exception:
            log.exception("pricing refresh crashed")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with SessionLocal() as db:
        await ensure_admin(db, get_settings())
        await clear_stale_run_flags(db)
    pricing_task = asyncio.create_task(_pricing_refresher())
    try:
        yield
    finally:
        pricing_task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(title="Travel Agent API", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    # Separate from /api/health on purpose: a lastminute outage must not mark the container
    # unhealthy (autoheal would restart it for nothing). Cached so the probe can't be used to
    # flood the upstream MCP.
    mcp_health: dict = {"at": 0.0, "body": None}

    @app.get("/api/health/mcp")
    async def health_mcp():
        now = time.monotonic()
        if mcp_health["body"] is None or now - mcp_health["at"] > MCP_HEALTH_TTL:
            try:
                async with asyncio.timeout(20):
                    tools = await get_mcp().health()
                body = {"status": "ok", "tools": len(tools)}
            except Exception as exc:
                log.warning("MCP health check failed: %s", type(exc).__name__)
                body = {"status": "unavailable"}
            mcp_health.update(at=now, body=body)
        body = mcp_health["body"]
        return JSONResponse(body, status_code=200 if body["status"] == "ok" else 503)

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(chats.router)
    app.include_router(chat_groups.router)
    app.include_router(me.router)
    app.include_router(agent.router)
    app.include_router(go.router)
    app.include_router(properties.router)
    return app

app = create_app()
