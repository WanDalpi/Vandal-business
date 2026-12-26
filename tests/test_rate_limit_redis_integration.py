"""Redis-backed rate-limit integration and lifecycle tests."""
import asyncio
import os
import uuid

import pytest
from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.security import rate_limit


def make_request(host: str) -> Request:
    path = "/api/draft-reply"
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [],
            "client": (host, 12345),
            "server": ("test", 80),
        }
    )


def test_real_redis_counter_is_atomic_under_concurrent_requests(monkeypatch):
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        pytest.skip("REDIS_URL is required for the Redis integration test.")

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", redis_url)

    async def run():
        client = Redis.from_url(redis_url, decode_responses=True, max_connections=200)
        host = f"rate-limit-test-{uuid.uuid4()}"
        key = rate_limit._client_key(make_request(host), "draft_generation")
        # Keep the injected client and its URL in the same state expected by
        # _get_redis(); otherwise the test exercises a configuration error.
        monkeypatch.setattr(rate_limit, "_redis_client", client)
        monkeypatch.setattr(rate_limit, "_redis_client_url", redis_url)
        try:
            await client.delete(key)
            responses = await asyncio.gather(
                *(rate_limit.enforce_rate_limit(make_request(host)) for _ in range(100))
            )

            allowed = sum(response is None for response in responses)
            limited = [response for response in responses if response is not None]
            assert allowed == 20
            assert len(limited) == 80
            assert all(response.status_code == 429 for response in limited)
            assert all(response.headers["Retry-After"] for response in limited)

            assert await client.get(key) == "100"
            ttl_ms = await client.pttl(key)
            assert 0 < ttl_ms <= rate_limit._WINDOW_MS
        finally:
            await client.delete(key)
            await client.aclose()

    asyncio.run(run())


def test_redis_connection_failure_fails_closed(monkeypatch):
    class OfflineRedis:
        async def eval(self, *_args, **_kwargs):
            raise RedisConnectionError("simulated Redis outage")

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setattr(rate_limit, "_get_redis", lambda: OfflineRedis())

    response = asyncio.run(rate_limit.enforce_rate_limit(make_request("198.51.100.77")))

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert response.headers["Cache-Control"] == "no-store"


def test_shutdown_closes_and_clears_shared_redis_client(monkeypatch):
    class CloseTrackingRedis:
        def __init__(self):
            self.closed = False

        async def aclose(self):
            self.closed = True

    client = CloseTrackingRedis()
    monkeypatch.setattr(rate_limit, "_redis_client", client)
    monkeypatch.setattr(rate_limit, "_redis_client_url", "redis://localhost:6379/0")

    asyncio.run(rate_limit.close_rate_limit_client())

    assert client.closed is True
    assert rate_limit._redis_client is None
    assert rate_limit._redis_client_url is None
