"""Unit and live-Redis integration tests for access-token revocation."""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from app.security import token_revocation
from app.security.token_revocation import (
    TokenRevocationUnavailable,
    is_token_revoked,
    revoke_token,
)


REDIS_URL = os.getenv("REDIS_URL")


@pytest.fixture
def live_redis(monkeypatch):
    if not REDIS_URL:
        pytest.skip("Live Redis integration tests require REDIS_URL.")
    client = Redis.from_url(REDIS_URL, decode_responses=True)
    monkeypatch.setattr(token_revocation, "_get_redis", lambda: client)
    return client


def claims(*, issuer=None, jti=None):
    return {
        "iss": issuer or "https://vandal-integration.example/",
        "jti": jti or str(uuid4()),
        "exp": (datetime.now(timezone.utc) + timedelta(minutes=3)).timestamp(),
    }


def test_live_redis_revoke_and_check_round_trip(live_redis):
    token_claims = claims()

    async def run():
        try:
            await revoke_token(token_claims)
            assert await is_token_revoked(token_claims) is True
            key = token_revocation._revocation_key(token_claims)
            assert await live_redis.ttl(key) > 0
            await live_redis.delete(key)
        finally:
            await live_redis.aclose()

    asyncio.run(run())


def test_concurrent_revocations_are_visible_to_all_workers(live_redis):
    token_claims = claims()

    async def run():
        try:
            # Simulate many API workers racing to revoke the same token.
            await asyncio.gather(*(revoke_token(token_claims) for _ in range(64)))
            checks = await asyncio.gather(
                *(is_token_revoked(token_claims) for _ in range(128))
            )
            assert all(checks)
            key = token_revocation._revocation_key(token_claims)
            assert await live_redis.ttl(key) > 0
            await live_redis.delete(key)
        finally:
            await live_redis.aclose()

    asyncio.run(run())


def test_concurrent_read_revoke_race_has_consistent_final_state(live_redis):
    token_claims = claims()

    async def run():
        try:
            start = asyncio.Event()

            async def check_after_start():
                await start.wait()
                return await is_token_revoked(token_claims)

            async def revoke_after_start():
                await start.wait()
                await revoke_token(token_claims)

            readers = [check_after_start() for _ in range(64)]
            writers = [revoke_after_start() for _ in range(8)]
            start.set()
            # A read racing with logout may legitimately complete before the
            # revocation write. Every read after all writes must observe revocation.
            await asyncio.gather(*readers, *writers)
            final_checks = await asyncio.gather(
                *(is_token_revoked(token_claims) for _ in range(64))
            )
            assert all(final_checks)
            key = token_revocation._revocation_key(token_claims)
            await live_redis.delete(key)
        finally:
            await live_redis.aclose()

    asyncio.run(run())


def test_revocation_is_scoped_to_issuer_and_token_id(live_redis):
    token_id = str(uuid4())
    first = claims(issuer="https://issuer-one.example/", jti=token_id)
    second = claims(issuer="https://issuer-two.example/", jti=token_id)

    async def run():
        try:
            await revoke_token(first)
            assert await is_token_revoked(first) is True
            assert await is_token_revoked(second) is False
            await live_redis.delete(token_revocation._revocation_key(first))
        finally:
            await live_redis.aclose()

    asyncio.run(run())


def test_redis_read_error_is_translated_and_fails_closed(monkeypatch):
    class OfflineRedis:
        async def exists(self, _key):
            raise ConnectionError("simulated Redis outage")

    monkeypatch.setattr(token_revocation, "_get_redis", lambda: OfflineRedis())

    with pytest.raises(TokenRevocationUnavailable):
        asyncio.run(is_token_revoked(claims()))


def test_redis_write_error_is_translated(monkeypatch):
    class OfflineRedis:
        async def set(self, *_args, **_kwargs):
            raise ConnectionError("simulated Redis outage")

    monkeypatch.setattr(token_revocation, "_get_redis", lambda: OfflineRedis())

    with pytest.raises(TokenRevocationUnavailable):
        asyncio.run(revoke_token(claims()))


def test_authenticated_dependency_rejects_live_revoked_access_token(live_redis, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    from app.security import oidc

    issuer = "https://vandal-live-redis.example/"
    audience = "https://api.vandal-live-redis.example"
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    token_claims = {
        "iss": issuer,
        "aud": audience,
        "sub": "operator|redis-integration",
        "client_id": "vandal-integration-client",
        "iat": now,
        "jti": str(uuid4()),
        "exp": now + timedelta(minutes=3),
    }
    token = jwt.encode(
        token_claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "redis-integration-key", "typ": "at+jwt"},
    )
    monkeypatch.setenv("OIDC_ISSUER", issuer)
    monkeypatch.setenv("OIDC_AUDIENCE", audience)
    monkeypatch.setenv(
        "OIDC_JWKS_URL",
        "https://vandal-live-redis.example/.well-known/jwks.json",
    )
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "vandal-integration-client")
    monkeypatch.setattr(
        oidc,
        "_jwks_client",
        lambda _url: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(
                key=private_key.public_key()
            )
        ),
    )

    async def run():
        try:
            await revoke_token(token_claims)
            credentials = HTTPAuthorizationCredentials(
                scheme="Bearer",
                credentials=token,
            )
            with pytest.raises(HTTPException) as exc_info:
                await oidc.require_authenticated_operator(credentials)
            assert exc_info.value.status_code == 401
            assert exc_info.value.detail == "Access token has been revoked."
        finally:
            await live_redis.aclose()

    asyncio.run(run())


def test_authenticated_dependency_returns_503_on_real_redis_client_error(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    from app.security import oidc

    issuer = "https://vandal-outage.example/"
    audience = "https://api.vandal-outage.example"
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    token_claims = {
        "iss": issuer,
        "aud": audience,
        "sub": "operator|redis-outage",
        "client_id": "vandal-outage-client",
        "iat": now,
        "jti": str(uuid4()),
        "exp": now + timedelta(minutes=3),
    }
    token = jwt.encode(
        token_claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "redis-outage-key", "typ": "at+jwt"},
    )
    monkeypatch.setenv("OIDC_ISSUER", issuer)
    monkeypatch.setenv("OIDC_AUDIENCE", audience)
    monkeypatch.setenv(
        "OIDC_JWKS_URL",
        "https://vandal-outage.example/.well-known/jwks.json",
    )
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "vandal-outage-client")
    monkeypatch.setattr(
        oidc,
        "_jwks_client",
        lambda _url: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(
                key=private_key.public_key()
            )
        ),
    )

    class OfflineRedis:
        async def exists(self, _key):
            raise ConnectionError("simulated Redis connection loss")

    monkeypatch.setattr(token_revocation, "_get_redis", lambda: OfflineRedis())

    async def run():
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=token,
        )
        with pytest.raises(HTTPException) as exc_info:
            await oidc.require_authenticated_operator(credentials)
        assert exc_info.value.status_code == 503
        assert exc_info.value.headers["Retry-After"] == "5"

    asyncio.run(run())
