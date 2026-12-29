import asyncio
import logging
import time
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from app.routers import auth, admin, chats, agent, chat_groups, me, go, properties
from app.db import SessionLocal
from app.config import get_settings
from app.deps import get_mcp, require_admin, set_checkpointer
from app.checkpoint_retention import retention_loop
from app.bootstrap import clear_stale_run_flags, ensure_admin
from app.pricing import refresh_pricing
from app.tracing import setup_tracing

log = logging.getLogger(__name__)
MCP_HEALTH_TTL = 30.0  # seconds
MCP_STARTUP_TIMEOUT = 15.0  # seconds
CHECKPOINT_POOL_SIZE = 5


async def _pricing_refresher():
    # refresh_pricing no-ops while the cache is fresh, so an hourly tick just
    # retries failed fetches and picks up the daily refresh.
    while True:
        try:
            await asyncio.to_thread(refresh_pricing)
        except Exception:
            log.exception("pricing refresh crashed")
        await asyncio.sleep(3600)


async def _mcp_readiness() -> None:
    """List the MCP tools once at start-up: warms the shared session and the catalogue and
    logs an outage early. Never blocks start-up: /api/health must stay up (autoheal)."""
    try:
        async with asyncio.timeout(MCP_STARTUP_TIMEOUT):
            tools = await get_mcp().list_tools()
        log.info("MCP ready: %d tools", len(tools))
        for server, reason in getattr(get_mcp(), "disabled", {}).items():
            log.error("MCP provider %s disabled at start-up: %s", server, reason)
    except Exception as exc:
        log.warning("MCP not ready at start-up: %s", type(exc).__name__)


@asynccontextmanager
async def _postgres_checkpointer(conninfo: str):
    """LangGraph checkpointer on the app database, so chats survive a restart. setup() creates
    or migrates its own tables (checkpoint_*) and is idempotent."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool
    async with AsyncConnectionPool(
        conninfo, min_size=1, max_size=CHECKPOINT_POOL_SIZE, open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    ) as pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        yield saver


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_tracing()
    async with SessionLocal() as db:
        await ensure_admin(db, settings)
        await clear_stale_run_flags(db)
    async with _postgres_checkpointer(settings.checkpoint_conninfo) as saver:
        set_checkpointer(saver)
        await _mcp_readiness()
        pricing_task = asyncio.create_task(_pricing_refresher())
        retention_task = asyncio.create_task(
            retention_loop(saver.conn, settings.checkpoint_retention_days))
        try:
            yield
        finally:
            pricing_task.cancel()
            retention_task.cancel()
            await get_mcp().aclose()
            set_checkpointer(None)


def create_app() -> FastAPI:
    # FastAPI's native HTTP spans are off: Phoenix gets only the chat traces (app/tracing.py),
    # not the health checks and page requests.
    app = FastAPI(title="Travel Agent API", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json",
                  telemetry={"tracing": False, "metrics": False, "logs": False})

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    # Separate from /api/health on purpose: a provider outage must not mark the container
    # unhealthy (autoheal would restart it for nothing). Admin only and single-flight with a
    # 30 s cache, so the probe can't be used to flood the upstream MCP.
    mcp_health: dict = {"at": 0.0, "body": None}
    mcp_health_lock = asyncio.Lock()

    @app.get("/api/health/mcp", dependencies=[Depends(require_admin)])
    async def health_mcp():
        async with mcp_health_lock:
            now = time.monotonic()
            if mcp_health["body"] is None or now - mcp_health["at"] > MCP_HEALTH_TTL:
                try:
                    async with asyncio.timeout(20):
                        providers = await get_mcp().health()
                except Exception as exc:
                    log.warning("MCP health check failed: %s", type(exc).__name__)
                    providers = {}
                up = [n for n in providers.values() if isinstance(n, int)]
                # ok: every provider answers; degraded: some do (200, searches still run);
                # unavailable: none does.
                status = ("ok" if up and len(up) == len(providers)
                          else "degraded" if up else "unavailable")
                body = {"status": status, "tools": sum(up), "providers": providers}
                mcp_health.update(at=now, body=body)
            body = mcp_health["body"]
        return JSONResponse(body, status_code=503 if body["status"] == "unavailable" else 200)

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
