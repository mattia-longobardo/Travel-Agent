import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.config import get_settings
from app.deps import forget_chats, require_admin, get_session_store
from app.password_reset import RESET_TTL, issue_token, reset_url
from app.redis_client import get_redis
from app.models import Chat, ChatGroup, ChatShare, Group, Message, RunTelemetry, User, UserSettings
from app.pricing import MODEL_PRICING, cost_usd, usage_counts
from app.schemas import BulkResult, BulkUsersIn, GroupIn, UserCreate, UserOut, UsersPage, UserUpdate, UsersStats
from app.security import hash_password, normalize_email
from app.sessions import SessionStore

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _csv_safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s and s[0] in ("=", "+", "-", "@", "\t", "\r") else s


def _users_query(q: str | None, status: str, role: str, group_id: int | None):
    stmt = select(User)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(User.username.ilike(like) | User.email.ilike(like))
    if status == "active":
        stmt = stmt.where(User.is_active == True)  # noqa: E712
    elif status == "inactive":
        stmt = stmt.where(User.is_active == False)  # noqa: E712
    if role == "admin":
        stmt = stmt.where(User.is_admin == True)  # noqa: E712
    elif role == "user":
        stmt = stmt.where(User.is_admin == False)  # noqa: E712
    if group_id is not None:
        stmt = stmt.where(User.group_id == group_id)
    return stmt


_SORT_COLS = {"username": User.username, "email": User.email,
              "created_at": User.created_at, "is_active": User.is_active}


@router.get("/users", response_model=UsersPage)
async def list_users(
    q: str | None = None,
    status_: str = Query("all", alias="status"),
    role: str = Query("all"),
    group_id: int | None = None,
    sort: str = Query("username"),
    order: str = Query("asc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_session),
):
    base = _users_query(q, status_, role, group_id)
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    col = _SORT_COLS.get(sort, User.username)
    col = col.desc() if order == "desc" else col.asc()
    rows = (await db.execute(
        base.order_by(col).offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return {"items": rows, "total": int(total), "page": page, "page_size": page_size}


@router.get("/users/export.csv")
async def export_users_csv(
    q: str | None = None,
    status_: str = Query("all", alias="status"),
    role: str = Query("all"),
    group_id: int | None = None,
    db: AsyncSession = Depends(get_session),
):
    rows = (await db.execute(
        _users_query(q, status_, role, group_id).order_by(User.username))).scalars().all()
    groups = {g.id: g.name for g in (await db.execute(select(Group))).scalars().all()}
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    w.writerow(["id", "username", "email", "role", "active", "group"])
    for u in rows:
        w.writerow([_csv_safe(c) for c in (
            u.id, u.username, u.email, "admin" if u.is_admin else "user",
            "true" if u.is_active else "false", groups.get(u.group_id, ""))])
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=users.csv"})


@router.get("/users/stats", response_model=UsersStats)
async def users_stats(db: AsyncSession = Depends(get_session)):
    total = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    active = (await db.execute(select(func.count()).select_from(User)
                               .where(User.is_active == True))).scalar_one()  # noqa: E712
    admins = (await db.execute(select(func.count()).select_from(User)
                               .where(User.is_admin == True))).scalar_one()  # noqa: E712
    return {"total": int(total), "active": int(active),
            "inactive": int(total) - int(active), "admins": int(admins)}


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, db: AsyncSession = Depends(get_session)):
    if (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none():
        raise HTTPException(409, "Username taken")
    email = normalize_email(body.email)
    if (await db.execute(select(User).where(User.email == email))).scalar_one_or_none():
        raise HTTPException(409, "Email già in uso")
    u = User(username=body.username, email=email, password_hash=hash_password(body.password),
             group_id=body.group_id, is_admin=body.is_admin)
    db.add(u); await db.commit(); await db.refresh(u)
    return u


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: int, body: UserUpdate,
                      db: AsyncSession = Depends(get_session),
                      store: SessionStore = Depends(get_session_store)):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Not found")
    if body.username is not None and body.username != u.username:
        dup = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
        if dup:
            raise HTTPException(409, "Username già in uso")
        u.username = body.username
    if body.email is not None:
        email = normalize_email(body.email)
        if email != u.email:
            dup = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if dup:
                raise HTTPException(409, "Email già in uso")
            u.email = email
    if body.group_id is not None: u.group_id = body.group_id
    if body.is_admin is not None:
        if body.is_admin is False and u.is_admin:
            admin_count = (await db.execute(
                select(func.count()).select_from(User).where(User.is_admin == True))).scalar_one()
            if admin_count <= 1:
                raise HTTPException(400, "Deve restare almeno un amministratore")
        u.is_admin = body.is_admin
    if body.password is not None: u.password_hash = hash_password(body.password)
    if body.is_active is not None:
        u.is_active = body.is_active
        if body.is_active is False:
            await store.delete_user_sessions(u.id)
    await db.commit(); await db.refresh(u)
    return u


@router.post("/users/{user_id}/password-reset-link")
async def password_reset_link(user_id: int, db: AsyncSession = Depends(get_session),
                              redis=Depends(get_redis)):
    """Single-use reset link for the admin to pass on (users without a working e-mail, or no
    SMTP configured). A new link replaces the previous one of the same user."""
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Not found")
    if not u.is_active:
        raise HTTPException(400, "Utente disattivato")
    token = await issue_token(redis, u.id)
    return {"url": reset_url(get_settings(), token), "expires_in": RESET_TTL}


async def _purge_user_data(db: AsyncSession, user_ids: list[int]) -> None:
    if not user_ids:
        return
    owned_chat_ids = (await db.execute(
        select(Chat.id).where(Chat.owner_id.in_(user_ids)))).scalars().all()
    await db.execute(delete(RunTelemetry).where(
        (RunTelemetry.user_id.in_(user_ids)) | (RunTelemetry.owner_id.in_(user_ids))
        | (RunTelemetry.chat_id.in_(owned_chat_ids))))
    if owned_chat_ids:
        await db.execute(delete(Message).where(Message.chat_id.in_(owned_chat_ids)))
    await db.execute(delete(ChatShare).where(
        (ChatShare.user_id.in_(user_ids)) | (ChatShare.chat_id.in_(owned_chat_ids))))
    await db.execute(delete(Chat).where(Chat.owner_id.in_(user_ids)))
    await db.execute(delete(ChatGroup).where(ChatGroup.owner_id.in_(user_ids)))
    await db.execute(delete(UserSettings).where(UserSettings.user_id.in_(user_ids)))
    await db.execute(delete(User).where(User.id.in_(user_ids)))
    await forget_chats(owned_chat_ids)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int,
                      me: User = Depends(require_admin),
                      db: AsyncSession = Depends(get_session),
                      store: SessionStore = Depends(get_session_store)):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Not found")
    if u.id == me.id:
        raise HTTPException(400, "Non puoi eliminare il tuo stesso account")
    if u.is_admin:
        admin_count = (await db.execute(
            select(func.count()).select_from(User).where(User.is_admin == True))).scalar_one()  # noqa: E712
        if admin_count <= 1:
            raise HTTPException(400, "Deve restare almeno un amministratore")

    await _purge_user_data(db, [user_id])
    await db.commit()
    await store.delete_user_sessions(user_id)


@router.post("/users/bulk", response_model=BulkResult)
async def bulk_users(body: BulkUsersIn,
                     me: User = Depends(require_admin),
                     db: AsyncSession = Depends(get_session),
                     store: SessionStore = Depends(get_session_store)):
    if body.action not in {"activate", "deactivate", "set_group", "set_admin", "delete"}:
        raise HTTPException(400, "Azione non valida")
    if body.all_matching:
        f = body.filters or {}
        stmt = _users_query(f.get("q"), f.get("status", "all"),
                            f.get("role", "all"), f.get("group_id"))
        ids = (await db.execute(stmt.with_only_columns(User.id))).scalars().all()
    else:
        ids = list(body.user_ids or [])

    users = {u.id: u for u in (await db.execute(
        select(User).where(User.id.in_(ids)))).scalars().all()}
    total_admins = (await db.execute(
        select(func.count()).select_from(User).where(User.is_admin == True))).scalar_one()  # noqa: E712

    remaining_admins = int(total_admins)
    skipped: list[dict] = []
    targets: list[User] = []
    for uid in ids:
        u = users.get(uid)
        if u is None:
            continue
        if u.id == me.id:
            skipped.append({"id": uid, "reason": "self"}); continue
        removes_admin = u.is_admin and (
            body.action == "delete" or (body.action == "set_admin" and body.value is False))
        if removes_admin:
            if remaining_admins <= 1:
                skipped.append({"id": uid, "reason": "last_admin"}); continue
            remaining_admins -= 1
        targets.append(u)

    target_ids = [u.id for u in targets]
    if body.action == "activate":
        for u in targets: u.is_active = True
    elif body.action == "deactivate":
        for u in targets:
            u.is_active = False
    elif body.action == "set_group":
        for u in targets: u.group_id = body.group_id
    elif body.action == "set_admin":
        for u in targets: u.is_admin = bool(body.value)
    elif body.action == "delete":
        await _purge_user_data(db, target_ids)

    await db.commit()
    if body.action in {"deactivate", "delete"}:
        for uid in target_ids:
            await store.delete_user_sessions(uid)
    return {"affected": len(target_ids), "skipped": skipped}


@router.get("/groups")
async def list_groups(db: AsyncSession = Depends(get_session)):
    rows = (await db.execute(select(Group))).scalars().all()
    return [{"id": g.id, "name": g.name} for g in rows]


@router.post("/groups", status_code=status.HTTP_201_CREATED)
async def create_group(body: GroupIn, db: AsyncSession = Depends(get_session)):
    g = Group(name=body.name)
    db.add(g); await db.commit(); await db.refresh(g)
    return {"id": g.id, "name": g.name}


# --- Costs (admin-only, behind require_admin via the router dependency) ----------------
# Chat analysis (prompts, answers, tool calls, latency) is in Phoenix (app/tracing.py); the app
# keeps only the LLM cost of run_telemetry.


_RANGE_DAYS = {"7d": 7, "30d": 30, "90d": 90}


def _cutoff(range_: str):
    if range_ == "all":
        return None
    days = _RANGE_DAYS.get(range_, 30)
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=days - 1)


def _run_owner():
    """Owner of a run's chat: saved on the run (b7), else the chat's owner, else (row before b7
    of a deleted chat) the run's user. The run queries outer-join chats."""
    return func.coalesce(RunTelemetry.owner_id, Chat.owner_id, RunTelemetry.user_id)


def _run_stmt(*columns, cutoff, user_id: int | None):
    stmt = (select(*columns).select_from(RunTelemetry)
            .join(Chat, RunTelemetry.chat_id == Chat.id, isouter=True))
    if cutoff is not None:
        stmt = stmt.where(RunTelemetry.created_at >= cutoff)
    if user_id is not None:
        stmt = stmt.where(_run_owner() == user_id)
    return stmt


def _per_model_row():
    """Rows written with per-model telemetry carry their own cost (NULL = unpriced)."""
    return RunTelemetry.usage_by_model.is_not(None)


def _run_cost_expr():
    """Cost of one run: the stored per-model cost, or for older rows all tokens at ``model``."""
    whens = [
        (RunTelemetry.model == model,
         (func.coalesce(RunTelemetry.prompt_tokens, 0) * rates["input"]
          + func.coalesce(RunTelemetry.completion_tokens, 0) * rates["output"]) / 1_000_000)
        for model, rates in MODEL_PRICING.items()
    ]
    return case((_per_model_row(), RunTelemetry.cost_usd), *whens, else_=None)


def _run_unpriced_expr():
    whens = [(RunTelemetry.model == model, 0) for model in MODEL_PRICING]
    return case((_per_model_row(), case((RunTelemetry.cost_usd.is_(None), 1), else_=0)),
                *whens, else_=1)


def _usage_split(model, usage_by_model, prompt, completion) -> dict[str | None, tuple]:
    """(prompt, completion, cached, cache_write) tokens of one run per model; older rows count
    all tokens on the main ``model``."""
    if usage_by_model is not None:
        return {m: usage_counts(u) for m, u in usage_by_model.items()}
    return {model: (int(prompt or 0), int(completion or 0), 0, 0)}


async def _model_cost_rows(db: AsyncSession, cutoff, user_id: int | None) -> list[dict]:
    """Per-model breakdown: a run counts once for every model it called."""
    stmt = _run_stmt(RunTelemetry.model, RunTelemetry.usage_by_model, RunTelemetry.prompt_tokens,
                     RunTelemetry.completion_tokens, cutoff=cutoff, user_id=user_id)
    agg: dict[str | None, dict] = {}
    for model, usage, p, c in (await db.execute(stmt)).all():
        for m, (mp, mc, mk, mw) in _usage_split(model, usage, p, c).items():
            a = agg.setdefault(m, {"runs": 0, "p": 0, "c": 0, "k": 0, "w": 0})
            a["runs"] += 1
            a["p"] += mp
            a["c"] += mc
            a["k"] += mk
            a["w"] += mw
    out = []
    for model, a in agg.items():
        runs = a["runs"]
        run_cost = cost_usd(model, a["p"], a["c"], a["k"], a["w"])
        out.append({
            "model": model, "runs": runs, "prompt_tokens": a["p"],
            "completion_tokens": a["c"], "total_tokens": a["p"] + a["c"],
            "cached_tokens": a["k"], "cost_usd": run_cost,
            "cost_per_run_usd": round(run_cost / runs, 6) if run_cost is not None and runs else None,
        })
    out.sort(key=lambda r: r["total_tokens"], reverse=True)
    return out


@router.get("/costs")
async def costs(
    range: str = Query("30d"),
    user_id: int | None = None,
    db: AsyncSession = Depends(get_session),
):
    """LLM tokens and cost of the runs in the period, per day and per model."""
    cutoff = _cutoff(range)
    totals = _run_stmt(
        func.count(),
        func.coalesce(func.sum(RunTelemetry.prompt_tokens), 0),
        func.coalesce(func.sum(RunTelemetry.completion_tokens), 0),
        func.coalesce(func.sum(RunTelemetry.total_tokens), 0),
        func.coalesce(func.sum(_run_cost_expr()), 0),
        func.coalesce(func.max(_run_unpriced_expr()), 0),
        cutoff=cutoff, user_id=user_id)
    runs, p_tok, c_tok, t_tok, total_cost, any_unpriced = (await db.execute(totals)).one()

    by_day_q = _run_stmt(
        func.date(RunTelemetry.created_at).label("day"),
        func.count(),
        func.coalesce(func.sum(RunTelemetry.total_tokens), 0),
        func.coalesce(func.sum(_run_cost_expr()), 0),
        func.coalesce(func.max(_run_unpriced_expr()), 0),
        cutoff=cutoff, user_id=user_id).group_by("day").order_by("day")
    rows = {
        str(day): {"day": str(day), "runs": int(n), "tokens": int(tokens),
                   "estimated_cost_usd": round(float(cost or 0), 6), "has_unpriced": bool(unpriced)}
        for day, n, tokens, cost, unpriced in (await db.execute(by_day_q)).all()
    }
    if cutoff is None:
        by_day = list(rows.values())
    else:
        by_day = []
        day = cutoff.date()
        today = datetime.now(timezone.utc).date()
        while day <= today:
            key = day.isoformat()
            by_day.append(rows.get(key, {"day": key, "runs": 0, "tokens": 0,
                                         "estimated_cost_usd": 0.0, "has_unpriced": False}))
            day += timedelta(days=1)

    return {
        "runs": int(runs), "prompt_tokens": int(p_tok), "completion_tokens": int(c_tok),
        "total_tokens": int(t_tok), "estimated_cost_usd": round(float(total_cost or 0), 6),
        "has_unpriced": bool(any_unpriced), "by_day": by_day,
        "models": await _model_cost_rows(db, cutoff, user_id),
    }


@router.get("/costs/owners")
async def cost_owners(db: AsyncSession = Depends(get_session)):
    # Owners of a chat or of a run: a user whose chats are all deleted keeps its runs.
    run_owners = (select(_run_owner()).select_from(RunTelemetry)
                  .join(Chat, RunTelemetry.chat_id == Chat.id, isouter=True))
    rows = (await db.execute(
        select(User.id, User.username)
        .where(User.id.in_(select(Chat.owner_id).union(run_owners)))
        .order_by(User.username))).all()
    return [{"id": uid, "username": name} for uid, name in rows]
