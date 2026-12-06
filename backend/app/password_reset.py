"""Password reset tokens and the reset e-mail.

A token is shown once (e-mail or admin link) and Redis keeps only its SHA-256, so a Redis dump
cannot be replayed. GETDEL makes it single use; a reset with any token of a user invalidates
the others. No database table: the token lives only as long as its TTL.
"""
import asyncio
import hashlib
import logging
import secrets
import smtplib
import ssl
from email.message import EmailMessage

from app.config import Settings

log = logging.getLogger(__name__)

RESET_TTL = 3600  # seconds
MIN_PASSWORD_LEN = 12
_KEY = "pwreset:{}"  # sha256(token) -> user_id
_USER_KEY = "pwreset_user:{}"  # user_id -> set of sha256 of the valid tokens


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _drop_user_tokens(redis, user_id: int) -> None:
    for old in await redis.smembers(_USER_KEY.format(user_id)):
        await redis.delete(_KEY.format(old))
    await redis.delete(_USER_KEY.format(user_id))


async def issue_token(redis, user_id: int, replace: bool = True) -> str:
    """A new token. ``replace`` (admin link) invalidates the user's other tokens; an e-mail
    token is added next to them, so a request by a third party cannot kill the admin link."""
    if replace:
        await _drop_user_tokens(redis, user_id)
    token = secrets.token_urlsafe(32)
    digest = _digest(token)
    await redis.set(_KEY.format(digest), user_id, ex=RESET_TTL)
    await redis.sadd(_USER_KEY.format(user_id), digest)
    await redis.expire(_USER_KEY.format(user_id), RESET_TTL)
    return token


async def consume_token(redis, token: str) -> int | None:
    """The user id of a valid token; that token and every other token of the user are
    deleted. None when unknown, expired or used."""
    if not token:
        return None
    val = await redis.getdel(_KEY.format(_digest(token)))
    if val is None:
        return None
    await _drop_user_tokens(redis, int(val))
    return int(val)


def reset_url(settings: Settings, token: str) -> str:
    # In the fragment: the browser never sends it to the server, so no access log stores it.
    return f"https://{settings.travel_host}/reset-password#{token}"


def _send(settings: Settings, to: str, url: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "Travel Agent: reimposta la password"
    msg["From"] = settings.smtp_from or settings.smtp_user
    msg["To"] = to
    msg.set_content(
        "Hai chiesto di reimpostare la password di Travel Agent.\n\n"
        f"Apri questo link entro {RESET_TTL // 60} minuti (vale una sola volta):\n{url}\n\n"
        "Se non sei stato tu, ignora questa email: la password resta la stessa.\n")
    ctx = ssl.create_default_context()
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, 465, context=ctx, timeout=20) as s:
            s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
            s.starttls(context=ctx)
            s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)


async def send_reset_email(settings: Settings, to: str, url: str) -> None:
    """Best effort: an SMTP failure is logged, never shown (the answer must not change)."""
    try:
        await asyncio.to_thread(_send, settings, to, url)
    except Exception as exc:
        log.warning("password reset e-mail not sent: %s", type(exc).__name__)
