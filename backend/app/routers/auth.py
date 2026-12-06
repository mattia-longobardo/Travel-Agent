from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Response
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


# Same answer for every e-mail (no user enumeration); the e-mail goes out after the response,
# so the response time does not depend on the account either.
RESET_REQUESTED = {"status": "ok", "detail": "Se l'email corrisponde a un account attivo, "
                   "riceverai un link per reimpostare la password."}
RESET_LIMIT_PER_EMAIL = 3
RESET_LIMIT_GLOBAL = 30  # e-mails sent through Stalwart, whatever the client IP
RESET_WINDOW = 900  # seconds


async def _under_global_cap(redis) -> bool:
    """Above the cap the e-mail is skipped silently: a 429 here would depend on the account."""
    count = await redis.incr("travel:pwreset:sent")
    if count == 1:
        await redis.expire("travel:pwreset:sent", RESET_WINDOW)
    return count <= RESET_LIMIT_GLOBAL


@router.post("/password-reset/request")
async def request_password_reset(body: PasswordResetRequestIn, background: BackgroundTasks,
                                 db: AsyncSession = Depends(get_session),
                                 redis=Depends(get_redis)):
    email = normalize_email(body.email)
    await check_rate(redis, f"travel:pwreset:{email}", RESET_LIMIT_PER_EMAIL, RESET_WINDOW)
    settings = get_settings()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user and user.is_active and settings.smtp_host and await _under_global_cap(redis):
        token = await issue_token(redis, user.id)
        background.add_task(send_reset_email, settings, user.email, reset_url(settings, token))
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
