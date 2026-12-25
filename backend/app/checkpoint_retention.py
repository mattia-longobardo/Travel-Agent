"""Retention of the LangGraph agent state (checkpoint_* tables of the app database) and of
the usage analytics (run_telemetry).

A thread is deleted when its chat no longer exists (chat deleted, trash emptied, or a failed
best-effort forget_chats) or when its newest checkpoint is older than the retention window.
The chat messages stay in `messages`: only the agent state of the thread is lost.
The analytics rows outlive their chat (no FK to chats or messages) and go after 365 days."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from app.db import SessionLocal
from app.models import RunTelemetry

# App loggers have no handler (only WARNING+ reaches stderr); uvicorn's logger prints INFO.
log = logging.getLogger("uvicorn.error")
RETENTION_INTERVAL = 24 * 3600  # seconds
ANALYTICS_RETENTION_DAYS = 365  # Mattia's decision: usage data is kept one year

# checkpoints has no timestamp column: the activity time is the checkpoint's own ISO "ts".
# A thread with blobs or writes but no checkpoint is deleted only if its chat is gone.
STALE_THREADS = """
    threads AS (
        SELECT thread_id FROM checkpoints
        UNION SELECT thread_id FROM checkpoint_blobs
        UNION SELECT thread_id FROM checkpoint_writes),
    last_seen AS (
        SELECT thread_id, max((checkpoint->>'ts')::timestamptz) AS ts
        FROM checkpoints GROUP BY thread_id),
    stale AS (
        SELECT t.thread_id FROM threads t LEFT JOIN last_seen l USING (thread_id)
        WHERE NOT EXISTS (SELECT 1 FROM chats WHERE 'chat-' || chats.id = t.thread_id)
           OR l.ts < now() - make_interval(days => %(days)s))"""

# One statement, one snapshot: the three deletes see the same stale set.
PURGE = f"""
WITH {STALE_THREADS},
    w AS (DELETE FROM checkpoint_writes WHERE thread_id IN (SELECT thread_id FROM stale) RETURNING 1),
    b AS (DELETE FROM checkpoint_blobs WHERE thread_id IN (SELECT thread_id FROM stale) RETURNING 1),
    c AS (DELETE FROM checkpoints WHERE thread_id IN (SELECT thread_id FROM stale) RETURNING 1)
SELECT (SELECT count(*) FROM stale) AS threads, (SELECT count(*) FROM c) AS checkpoints,
       (SELECT count(*) FROM b) AS blobs, (SELECT count(*) FROM w) AS writes"""


async def purge_checkpoints(pool, days: int) -> dict:
    """Delete the stale threads and return the deleted row counts."""
    async with pool.connection() as conn:
        cur = await conn.execute(PURGE, {"days": days})
        counts = dict(await cur.fetchone())
    log.info("checkpoint retention (%d days): deleted %d threads, %d checkpoints, "
             "%d blobs, %d writes", days, counts["threads"], counts["checkpoints"],
             counts["blobs"], counts["writes"])
    return counts


async def purge_analytics(db, days: int = ANALYTICS_RETENTION_DAYS) -> int:
    """Delete the run_telemetry rows older than ``days``, deleted chats included."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    deleted = (await db.execute(delete(RunTelemetry).where(RunTelemetry.created_at < cutoff))).rowcount
    await db.commit()
    log.info("analytics retention (%d days): deleted %d runs", days, deleted)
    return deleted


async def retention_loop(pool, days: int) -> None:
    """Purge at start-up, then once a day. A failure is logged and retried the next day."""
    while True:
        try:
            await purge_checkpoints(pool, days)
        except Exception:
            log.exception("checkpoint retention failed")
        try:
            async with SessionLocal() as db:
                await purge_analytics(db)
        except Exception:
            log.exception("analytics retention failed")
        await asyncio.sleep(RETENTION_INTERVAL)
