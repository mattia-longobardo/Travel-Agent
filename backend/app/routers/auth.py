import ipaddress
import logging

from fastapi import (APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Request,
                     Response)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.config import get_settings
from app.deps import COOKIE_NAME, get_current_user, get_session_store
from app.models import User
from app.password_reset import (MIN_PASSWORD_LEN, consume_token, issue_token, reset_url,
                                send_reset_email)
from app.redis_client import check_rate, get_redis
from app.schemas import LoginIn, PasswordResetConfirmIn, PasswordResetRequestIn, UserOut
from app.security import hash_password, normalize_email, verify_password
from app.sessions import SessionStore

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

@router.post("/login", response_model=UserOut)
async def login(body: LoginIn, response: Response,
                db: AsyncSession = Depends(get_session),
                store: SessionStore = Depends(get_session_store)):
    user = (await db.execute(select(User).where(User.email == normalize_email(body.email)))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    sid = await store.create(user.id)
    response.set_cookie(COOKIE_NAME, sid, httponly=True, secure=True, samesite="lax", max_age=7*24*3600, path="/")
    return user

@router.post("/logout")
async def logout(response: Response,
                 travel_session: str | None = Cookie(default=None),
                 store: SessionStore = Depends(get_session_store)):
    if travel_session:
        await store.delete(travel_session)
    response.delete_cookie(COOKIE_NAME, path="/", secure=True, samesite="lax")
    return {"status": "ok"}

@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


# Same answer for every e-mail (no user enumeration). The handler only checks the limits that
# do not depend on the account; lookup, token and e-mail run after the response, so the
# response time does not depend on the account either.
RESET_REQUESTED = {"status": "ok", "detail": "Se l'email corrisponde a un account attivo, "
                   "riceverai un link per reimpostare la password."}
RESET_LIMIT_PER_EMAIL = 3
RESET_LIMIT_PER_IP = 10
RESET_LIMIT_GLOBAL = 30  # e-mails sent through Stalwart, whatever the client IP
RESET_WINDOW = 900  # seconds; also the cooldown between two e-mails to the same user
RESET_LIMIT_PER_DAY = 5  # e-mails to the same user


def client_ip(request: Request) -> str:
    """The client address. The backend is reached through Next.js on loopback, behind Traefik:
    only then is X-Forwarded-For read, and the client is its right-most public address (the
    one the proxies appended; entries on its left can be forged by the client)."""
    peer = request.client.host if request.client else ""
    if peer not in ("127.0.0.1", "::1"):
        return peer
    hops = []
    for part in request.headers.get("x-forwarded-for", "").split(","):
        try:
            hops.append(ipaddress.ip_address(part.strip()))
        except ValueError:
            continue
    for ip in reversed(hops):
        if ip.is_global:
            return str(ip)
    return str(hops[0]) if hops else peer  # LAN client: only private addresses


async def _under_global_cap(redis) -> bool:
    """Above the cap the e-mail is skipped: a 429 here would depend on the account."""
    count = await redis.incr("travel:pwreset:sent")
    if count == 1:
        await redis.expire("travel:pwreset:sent", RESET_WINDOW)
    if count == RESET_LIMIT_GLOBAL + 1:
        log.warning("password reset: global cap of %d e-mails per %d s reached, e-mails "
                    "skipped until the window ends", RESET_LIMIT_GLOBAL, RESET_WINDOW)
    return count <= RESET_LIMIT_GLOBAL


async def _user_cooldown_ok(redis, user_id: int) -> bool:
    """At most one e-mail per RESET_WINDOW and RESET_LIMIT_PER_DAY per day to the same user."""
    if not await redis.set(f"travel:pwreset:cooldown:{user_id}", 1, nx=True, ex=RESET_WINDOW):
        return False
    day = await redis.incr(f"travel:pwreset:day:{user_id}")
    if day == 1:
        await redis.expire(f"travel:pwreset:day:{user_id}", 86400)
    return day <= RESET_LIMIT_PER_DAY


async def _process_reset(db: AsyncSession, redis, email: str) -> None:
    """Background part of the request; errors are logged only (the answer is already sent)."""
    settings = get_settings()
    try:
        if not settings.smtp_host:
            return
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if not (user and user.is_active):
            return
        if not await _user_cooldown_ok(redis, user.id) or not await _under_global_cap(redis):
            return
        token = await issue_token(redis, user.id, replace=False)
    except Exception:
        log.exception("password reset request failed")
        return
    finally:
        await db.close()
    await send_reset_email(settings, user.email, reset_url(settings, token))


@router.post("/password-reset/request")
async def request_password_reset(body: PasswordResetRequestIn, request: Request,
                                 background: BackgroundTasks,
                                 db: AsyncSession = Depends(get_session),
                                 redis=Depends(get_redis)):
    email = normalize_email(body.email)
    await check_rate(redis, f"travel:pwreset:ip:{client_ip(request)}", RESET_LIMIT_PER_IP,
                     RESET_WINDOW)
    await check_rate(redis, f"travel:pwreset:{email}", RESET_LIMIT_PER_EMAIL, RESET_WINDOW)
    # The session closes with the request; SQLAlchemy reopens it on first use in the task.
    background.add_task(_process_reset, db, redis, email)
    return RESET_REQUESTED


@router.post("/password-reset/confirm")
async def confirm_password_reset(body: PasswordResetConfirmIn,
                                 db: AsyncSession = Depends(get_session),
                                 redis=Depends(get_redis),
                                 store: SessionStore = Depends(get_session_store)):
    if len(body.new_password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"La password deve avere almeno {MIN_PASSWORD_LEN} caratteri")
    user_id = await consume_token(redis, body.token)
    user = await db.get(User, user_id) if user_id is not None else None
    if user is None or not user.is_active:
        raise HTTPException(400, "Link non valido o scaduto")
    user.password_hash = hash_password(body.new_password)
    await db.commit()
    await store.delete_user_sessions(user.id)  # every open session must log in again
    return {"status": "ok"}
