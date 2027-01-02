import asyncio
import os
import uuid

import pytest
from fastapi import Request
from redis.asyncio import Redis

from app.security import rate_limit


class FakeRedis:
    def __init__(self):
        self.counts = {}

    async def eval(self, _script, _key_count, key, _window):
        self.counts[key] = self.counts.get(key, 0) + 1
        return [self.counts[key], 60_000]


def make_request(path="/api/draft-reply", host="198.51.100.10", method="POST"):
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [],
        "client": (host, 12345),
        "server": ("test", 80),
    }
    return Request(scope)


def test_scopes_apply_stricter_limits_to_sensitive_endpoints():
    assert rate_limit._scope_for("/api/invitations/accept") == "invitation_accept"
    assert rate_limit._scope_for("/api/companies/123/invitations") == "invitation_create"
    assert rate_limit._scope_for("/api/draft-reply") == "draft_generation"
    assert rate_limit._scope_for("/api/pi/auth/verify") == "pi_verify"
    assert rate_limit._scope_for("/api/pi/auth/link-intent") == "pi_link_intent"
    assert rate_limit._scope_for("/api/pi/auth/link") == "pi_link"
    assert rate_limit._scope_for("/api/pi/workspace/first") == "pi_first_workspace"
    assert rate_limit._scope_for("/api/companies/123") == "api"


def test_client_keys_hash_ip_and_separate_scopes():
    request = make_request()
    invitation_key = rate_limit._client_key(request, "invitation_accept")
    api_key = rate_limit._client_key(request, "api")
    assert "198.51.100.10" not in invitation_key
    assert invitation_key != api_key

def test_client_key_ignores_untrusted_forwarded_for_header():
    direct = make_request(host="203.0.113.10")
    spoofed = make_request(host="203.0.113.10")
    spoofed.scope["headers"] = [(b"x-forwarded-for", b"198.51.100.77")]

    assert rate_limit._client_key(direct, "pi_verify") == rate_limit._client_key(
        spoofed, "pi_verify"
    )


def test_distributed_counter_allows_limit_then_returns_429(monkeypatch):
    fake = FakeRedis()
    test_url = "redis://localhost:6379/0"
    monkeypatch.setenv("REDIS_URL", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client_url", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client", fake)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    request = make_request()
    responses = []
    async def run():
        for _ in range(21):
            responses.append(await rate_limit.enforce_rate_limit(request))
    asyncio.run(run())
    assert all(item is None for item in responses[:20])
    assert responses[20].status_code == 429
    assert responses[20].headers["Retry-After"] == "60"


def test_sensitive_invitation_acceptance_is_limited_to_ten(monkeypatch):
    fake = FakeRedis()
    test_url = "redis://localhost:6379/0"
    monkeypatch.setenv("REDIS_URL", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client_url", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client", fake)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    request = make_request(path="/api/invitations/accept")
    responses = []
    async def run():
        for _ in range(11):
            responses.append(await rate_limit.enforce_rate_limit(request))
    asyncio.run(run())
    assert all(item is None for item in responses[:10])
    assert responses[10].status_code == 429


def test_missing_redis_fails_closed_when_enabled(monkeypatch):
    monkeypatch.setattr(rate_limit, "_redis_client", None)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.delenv("REDIS_URL", raising=False)
    response = asyncio.run(rate_limit.enforce_rate_limit(make_request()))
    assert response.status_code == 503


def test_disabled_and_non_api_requests_skip_redis(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setattr(rate_limit, "_redis_client", None)
    assert asyncio.run(rate_limit.enforce_rate_limit(make_request())) is None
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    assert asyncio.run(rate_limit.enforce_rate_limit(make_request(path="/"))) is None
    assert asyncio.run(rate_limit.enforce_rate_limit(make_request(method="OPTIONS"))) is None


def test_real_redis_lua_counter_is_atomic_and_repairs_missing_ttl(monkeypatch):
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        pytest.skip("REDIS_URL is not configured for the live Redis integration test.")

    async def run():
        client = Redis.from_url(redis_url, decode_responses=True, max_connections=100)
        monkeypatch.setattr(rate_limit, "_redis_client_url", redis_url)
        monkeypatch.setattr(rate_limit, "_redis_client", client)
        monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
        # A unique test host gives this run an isolated key. Never FLUSHDB a
        # shared staging/provider database: other workers may own unrelated keys.
        host = f"redis-integration-{uuid.uuid4()}"
        key_request = make_request(host=host)
        key = rate_limit._client_key(key_request, "draft_generation")
        try:
            await client.set(key, 1)
            assert await client.pttl(key) == -1
            assert await rate_limit.enforce_rate_limit(key_request) is None
            assert await client.pttl(key) > 0

            await client.delete(key)
            responses = await asyncio.gather(*(
                rate_limit.enforce_rate_limit(make_request(host=host))
                for _ in range(50)
            ))
            allowed = sum(response is None for response in responses)
            limited = sum(getattr(response, "status_code", None) == 429 for response in responses)
            assert allowed == 20
            assert limited == 30
            assert await client.get(key) == "50"
        finally:
            await client.delete(key)
            await client.aclose()
            monkeypatch.setattr(rate_limit, "_redis_client", None)

    asyncio.run(run())

def test_rate_limiting_cannot_be_disabled_in_staging_or_production(monkeypatch):
    for environment in ("staging", "production"):
        monkeypatch.setenv("APP_ENV", environment)
        monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
        assert rate_limit._enabled() is True

def test_rate_limiting_can_be_disabled_only_in_local_test_or_development(monkeypatch):
    for environment in ("development", "test"):
        monkeypatch.setenv("APP_ENV", environment)
        monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
        assert rate_limit._enabled() is False

def test_redis_connection_pool_has_a_hard_upper_bound(monkeypatch):
    captured = {}

    class FakeRedis:
        @classmethod
        def from_url(cls, url, **kwargs):
            captured["url"] = url
            captured["kwargs"] = kwargs
            return object()

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(rate_limit, "Redis", FakeRedis)
    monkeypatch.setattr(rate_limit, "_redis_client", None)
    monkeypatch.setattr(rate_limit, "_redis_client_url", None)

    rate_limit._get_redis()

    assert captured["kwargs"]["max_connections"] == 200
    assert captured["kwargs"]["socket_connect_timeout"] == 1
    assert captured["kwargs"]["socket_timeout"] == 1
    assert captured["kwargs"]["health_check_interval"] == 0

def test_missing_app_environment_fails_closed(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    response = asyncio.run(rate_limit.enforce_rate_limit(make_request()))
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"


def test_redis_failure_logs_exception_type_without_sensitive_details(monkeypatch, caplog):
    class BrokenRedis:
        async def eval(self, *_args):
            raise ConnectionError("connection failed for redis://user:secret@example.invalid")

    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "rediss://user:secret@example.invalid:6379")
    monkeypatch.setattr(rate_limit, "_redis_client", BrokenRedis())
    monkeypatch.setattr(rate_limit, "_redis_client_url", "rediss://user:secret@example.invalid:6379")

    with caplog.at_level("WARNING", logger=rate_limit.__name__):
        response = asyncio.run(rate_limit.enforce_rate_limit(make_request()))

    assert response.status_code == 503
    assert "ConnectionError" in caplog.text
    assert "secret" not in caplog.text
    assert "example.invalid" not in caplog.text


@pytest.mark.parametrize(("path", "limit"), [
    ("/api/pi/auth/verify", 10),
    ("/api/pi/auth/link-intent", 5),
    ("/api/pi/auth/link", 10),
    ("/api/pi/workspace/first", 3),
])
def test_pi_identity_endpoints_have_dedicated_distributed_limits(monkeypatch, path, limit):
    fake = FakeRedis()
    test_url = "redis://localhost:6379/0"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("REDIS_URL", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client_url", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client", fake)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    request = make_request(path=path)
    responses = []

    async def run():
        for _ in range(limit + 1):
            responses.append(await rate_limit.enforce_rate_limit(request))

    asyncio.run(run())
    assert all(item is None for item in responses[:limit])
    assert responses[limit].status_code == 429
