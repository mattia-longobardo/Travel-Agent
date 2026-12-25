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


async def test_email_cooldown_one_email_per_window(app_client, redis, sent):
    for _ in range(3):
        r = await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
        assert r.json() == auth.RESET_REQUESTED
    assert len(sent) == 1


async def test_email_daily_limit(app_client, redis, sent):
    for _ in range(auth.RESET_LIMIT_PER_DAY + 1):
        await redis.delete("travel:pwreset:cooldown:2", "travel:pwreset:b@x:sw")
        await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    assert len(sent) == auth.RESET_LIMIT_PER_DAY


async def test_email_request_keeps_the_admin_link_valid(app_client, redis, sent):
    await app_client.post("/api/auth/login", json={"email": "a@x", "password": "pw"})
    admin_url = (await app_client.post("/api/admin/users/2/password-reset-link")).json()["url"]
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    assert len(sent) == 1
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": _token(admin_url), "new_password": NEW_PW})
    assert r.status_code == 200
    # the reset with one link invalidates the other
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": _token(sent[0][1]), "new_password": NEW_PW})
    assert r.status_code == 400


async def test_admin_link_replaces_the_previous_tokens(app_client, redis):
    await app_client.post("/api/auth/login", json={"email": "a@x", "password": "pw"})
    first, second = [
        _token((await app_client.post("/api/admin/users/2/password-reset-link")).json()["url"])
        for _ in range(2)]
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": first, "new_password": NEW_PW})
    assert r.status_code == 400
    r = await app_client.post("/api/auth/password-reset/confirm",
                              json={"token": second, "new_password": NEW_PW})
    assert r.status_code == 200


async def test_request_rate_limited_per_ip(app_client, redis, sent):
    codes = [(await app_client.post("/api/auth/password-reset/request",
                                    json={"email": f"n{i}@x"})).status_code
             for i in range(auth.RESET_LIMIT_PER_IP + 1)]
    assert codes == [200] * auth.RESET_LIMIT_PER_IP + [429]


def _req(peer, xff=None):
    from starlette.requests import Request
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "client": (peer, 1), "headers": headers})


def test_client_ip_reads_forwarded_for_only_behind_the_local_proxy():
    # through Next.js: the right-most public address, a forged left entry is ignored
    assert auth.client_ip(_req("127.0.0.1", "6.6.6.6, 203.0.113.9, 172.18.0.1")) == "6.6.6.6"
    assert auth.client_ip(_req("127.0.0.1", "8.8.8.8, 9.9.9.9, 172.18.0.1")) == "9.9.9.9"
    assert auth.client_ip(_req("127.0.0.1", "192.168.1.20, 172.18.0.1")) == "192.168.1.20"
    assert auth.client_ip(_req("127.0.0.1")) == "127.0.0.1"
    # direct connection (not through the proxy): the header is not trusted
    assert auth.client_ip(_req("172.20.0.5", "1.2.3.4")) == "172.20.0.5"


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


async def test_global_cap_reached_is_logged(app_client, redis, sent, caplog):
    await redis.set("travel:pwreset:sent", auth.RESET_LIMIT_GLOBAL)
    await app_client.post("/api/auth/password-reset/request", json={"email": "b@x"})
    assert "global cap" in caplog.text


async def test_request_answers_before_the_account_lookup(app_client, redis, monkeypatch):
    """The handler does not read the account: lookup and token run in the background task."""
    seen = []

    async def fake_process(db, r, email):
        seen.append(email)
    monkeypatch.setattr(auth, "_process_reset", fake_process)
    r = await app_client.post("/api/auth/password-reset/request", json={"email": "B@x"})
    assert r.json() == auth.RESET_REQUESTED and seen == ["b@x"]
