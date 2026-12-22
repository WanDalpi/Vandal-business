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

    async def run():
        client = Redis.from_url(redis_url, decode_responses=True)
        host = f"rate-limit-test-{uuid.uuid4()}"
        request = make_request(host)
        key = rate_limit._client_key(request, "draft_generation")
        monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
        monkeypatch.setenv("REDIS_URL", redis_url)
        monkeypatch.setattr(rate_limit, "_redis_client", client)
        try:
            await client.delete(key)
            responses = await asyncio.gather(
                *(rate_limit.enforce_rate_limit(request) for _ in range(100))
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
            rate_limit._redis_client = None

    asyncio.run(run())


def test_redis_connection_failure_fails_closed(monkeypatch):
    class OfflineRedis:
        async def eval(self, *_args, **_kwargs):
            raise RedisConnectionError("simulated Redis outage")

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

    asyncio.run(rate_limit.close_rate_limit_client())

    assert client.closed is True
    assert rate_limit._redis_client is None
