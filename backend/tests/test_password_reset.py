import fakeredis.aioredis
import pytest

from app import password_reset
from app.config import get_settings
from app.redis_client import get_redis
from app.routers import auth

NEW_PW = "a-new-long-password"


@pytest.fixture
def redis(app_client):
    r = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app_client._transport.app.dependency_overrides[get_redis] = lambda: r
    return r


@pytest.fixture
def sent(monkeypatch):
    """SMTP configured, e-mails captured instead of sent."""
    out = []
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.test")

    async def fake_send(settings, to, url):
        out.append((to, url))
    monkeypatch.setattr(auth, "send_reset_email", fake_send)
    return out


def _token(url: str) -> str:
    return url.split("#", 1)[1]


async def test_request_same_answer_for_existing_and_unknown_email(app_client, redis, sent):
    known = await app_client.post("/api/auth/password-reset/request", json={"email": "B@x"})
    unknown = await app_client.post("/api/auth/password-reset/request", json={"email": "nobody@x"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert [to for to, _ in sent] == ["b@x"]
    assert sent[0][1].startswith("https://") and "/reset-password#" in sent[0][1]


async def test_redis_stores_only_the_token_hash(app_client, redis, sent):
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    token = _token(sent[0][1])
    keys = [k async for k in redis.scan_iter("pwreset:*")]
    assert keys and all(token not in k for k in keys)
    assert await redis.get(f"pwreset:{password_reset._digest(token)}") == "2"


async def test_valid_token_sets_password_and_ends_sessions(app_client, redis, sent):
    r = await app_client.post("/api/auth/login", json={"email": "b@x", "password": "pw"})
    assert r.status_code == 200
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": _token(sent[0][1]), "new_password": NEW_PW})
    assert r.status_code == 200
    assert (await app_client.get("/api/auth/me")).status_code == 401  # old session invalidated
    r = await app_client.post("/api/auth/login", json={"email": "b@x", "password": NEW_PW})
    assert r.status_code == 200


async def test_used_token_is_refused(app_client, redis, sent):
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    body = {"token": _token(sent[0][1]), "new_password": NEW_PW}
    assert (await app_client.post("/api/auth/password-reset/confirm", json=body)).status_code == 200
    again = await app_client.post("/api/auth/password-reset/confirm", json=body)
    assert again.status_code == 400


async def test_expired_token_is_refused(app_client, redis, sent):
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    token = _token(sent[0][1])
    await redis.delete(f"pwreset:{password_reset._digest(token)}")  # what the TTL does
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": token, "new_password": NEW_PW})
    assert r.status_code == 400


async def test_token_ttl_is_short(app_client, redis, sent):
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    ttl = await redis.ttl(f"pwreset:{password_reset._digest(_token(sent[0][1]))}")
    assert 0 < ttl <= password_reset.RESET_TTL


async def test_new_token_replaces_the_previous_one(app_client, redis, sent):
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    first, second = (_token(u) for _, u in sent)
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": first, "new_password": NEW_PW})
    assert r.status_code == 400
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": second, "new_password": NEW_PW})
    assert r.status_code == 200


async def test_short_password_keeps_the_token(app_client, redis, sent):
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    token = _token(sent[0][1])
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": token, "new_password": "short"})
    assert r.status_code == 400
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": token, "new_password": NEW_PW})
    assert r.status_code == 200


async def test_request_rate_limited_per_email(app_client, redis, sent):
    codes = [(await app_client.post("/api/auth/password-reset/request",
                                    json={"email": "nobody@x"})).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


async def test_no_smtp_sends_nothing_but_answers_the_same(app_client, redis, monkeypatch):
    calls = []

    async def fake_send(*a):
        calls.append(a)
    monkeypatch.setattr(auth, "send_reset_email", fake_send)
    r = await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    assert r.json() == auth.RESET_REQUESTED and calls == []


async def test_admin_reset_link(app_client, redis):
    assert (await app_client.post("/api/admin/users/2/password-reset-link")).status_code == 401
    await app_client.post("/api/auth/login", json={"email": "a@x", "password": "pw"})
    r = await app_client.post("/api/admin/users/2/password-reset-link")
    assert r.status_code == 200 and r.json()["expires_in"] == password_reset.RESET_TTL
    token = _token(r.json()["url"])
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": token, "new_password": NEW_PW})
    assert r.status_code == 200
    r = await app_client.post("/api/auth/login", json={"email": "b@x", "password": NEW_PW})
    assert r.status_code == 200


async def test_admin_reset_link_needs_admin(app_client, redis):
    await app_client.post("/api/auth/login", json={"email": "b@x", "password": "pw"})
    assert (await app_client.post("/api/admin/users/1/password-reset-link")).status_code == 403


async def test_global_cap_skips_the_email_with_the_same_answer(app_client, redis, sent):
    await redis.set("travel:pwreset:sent", auth.RESET_LIMIT_GLOBAL)
    r = await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    assert r.status_code == 200 and r.json() == auth.RESET_REQUESTED and sent == []
