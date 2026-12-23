import asyncio
from types import SimpleNamespace

import pytest
from fastapi import Request

from app.security import rate_limit


@pytest.fixture(autouse=True)
def configure_fake_redis_url(monkeypatch):
    test_url = "redis://localhost:6379/0"
    monkeypatch.setenv("REDIS_URL", test_url)
    monkeypatch.setattr(rate_limit, "_redis_client_url", test_url)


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
    assert rate_limit._scope_for("/api/companies/123") == "api"


def test_client_keys_hash_ip_and_separate_scopes():
    request = make_request()
    invitation_key = rate_limit._client_key(request, "invitation_accept")
    api_key = rate_limit._client_key(request, "api")
    assert "198.51.100.10" not in invitation_key
    assert invitation_key != api_key


def test_distributed_counter_allows_limit_then_returns_429(monkeypatch):
    fake = FakeRedis()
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
