"""Distributed API rate limiting backed by Redis.

The Redis Lua script makes increment + expiry atomic across workers and instances.
No in-process fallback is provided: when enabled, missing/unavailable Redis fails closed.
"""
import hashlib
import logging
import os

from fastapi import Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from app.security.transport import application_environment, validate_redis_transport

logger = logging.getLogger(__name__)

_WINDOW_MS = 60_000
_LIMITS = {
    "invitation_accept": 10,
    "invitation_create": 10,
    "draft_generation": 20,
    "pi_verify": 10,
    "pi_link_intent": 5,
    "pi_link": 10,
    "pi_first_workspace": 3,
    "api": 120,
}
_INCREMENT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('PTTL', KEYS[1])
if count == 1 or ttl < 0 then
  redis.call('PEXPIRE', KEYS[1], ARGV[1])
  ttl = redis.call('PTTL', KEYS[1])
end
return {count, ttl}
"""
_redis_client: Redis | None = None
_redis_client_url: str | None = None


def _enabled() -> bool:
    requested_disabled = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() in {
        "0", "false", "no", "off"
    }
    environment = application_environment()
    # Disabling the distributed limiter is permitted only in isolated local
    # development/test environments. A mistaken deployment variable must not
    # silently remove API abuse protection in Staging or Production.
    if requested_disabled and environment in {"staging", "production"}:
        return True
    return not requested_disabled


def _scope_for(path: str) -> str:
    if path == "/api/invitations/accept":
        return "invitation_accept"
    if path.endswith("/invitations") and path.startswith("/api/companies/"):
        return "invitation_create"
    if path == "/api/draft-reply":
        return "draft_generation"
    if path == "/api/pi/auth/verify":
        return "pi_verify"
    if path == "/api/pi/auth/link-intent":
        return "pi_link_intent"
    if path == "/api/pi/auth/link":
        return "pi_link"
    if path == "/api/pi/workspace/first":
        return "pi_first_workspace"
    return "api"


def _client_key(request: Request, scope: str) -> str:
    # Do not trust X-Forwarded-For here. Configure trusted-proxy handling at the
    # edge before enabling forwarded client addresses.
    host = request.client.host if request.client else "unknown"
    digest = hashlib.sha256(host.encode("utf-8")).hexdigest()
    return f"vandal:ratelimit:v1:{scope}:{digest}"


def _get_redis() -> Redis:
    global _redis_client, _redis_client_url
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        raise RuntimeError("REDIS_URL is required while API rate limiting is enabled.")
    validate_redis_transport(url)
    if _redis_client is not None and _redis_client_url != url:
        raise RuntimeError("REDIS_URL cannot change after the Redis client is initialized.")
    if _redis_client is None:
        redis_options = {
            "decode_responses": True,
            "max_connections": 200,
            "socket_connect_timeout": 1,
            "socket_keepalive": True,
            "socket_timeout": 1,
            # Upstash staging ACL intentionally denies PING. Redis commands used
            # by the limiter provide the health signal; redis-py must not issue
            # its automatic PING probe on this restricted connection.
            "health_check_interval": 0,
        }
        if url.lower().startswith("rediss://"):
            redis_options.update(
                ssl_cert_reqs="required",
                ssl_check_hostname=True,
            )
        _redis_client = Redis.from_url(url, **redis_options)
        _redis_client_url = url
    return _redis_client


async def enforce_rate_limit(request: Request):
    """Return a 429/503 response when the request must not continue, else None."""
    if not request.url.path.startswith("/api/") or request.method == "OPTIONS":
        return None
    try:
        if not _enabled():
            return None
    except ValueError:
        return JSONResponse(
            status_code=503,
            content={"detail": "API protection is temporarily unavailable."},
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        )

    scope = _scope_for(request.url.path)
    limit = _LIMITS[scope]
    try:
        result = await _get_redis().eval(
            _INCREMENT_SCRIPT,
            1,
            _client_key(request, scope),
            _WINDOW_MS,
        )
        count, ttl_ms = int(result[0]), max(int(result[1]), 1)
    except Exception as exc:
        # Record only the exception class. Redis URLs, credentials, keys, and
        # customer/request data must never enter application logs.
        logger.warning("Redis rate-limit operation failed (%s)", type(exc).__name__)
        # Never silently fall back to per-process counters: that would give a
        # false security guarantee in multi-worker or multi-instance deployments.
        return JSONResponse(
            status_code=503,
            content={"detail": "API protection is temporarily unavailable."},
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        )

    remaining = max(limit - count, 0)
    reset_seconds = max((ttl_ms + 999) // 1000, 1)
    headers = {
        "X-RateLimit-Limit": str(limit),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Reset": str(reset_seconds),
        "Cache-Control": "no-store",
    }
    if count > limit:
        headers["Retry-After"] = str(reset_seconds)
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please try again later."},
            headers=headers,
        )
    request.state.rate_limit_headers = headers
    return None


async def close_rate_limit_client() -> None:
    global _redis_client, _redis_client_url
    client = _redis_client
    _redis_client = None
    _redis_client_url = None
    if client is not None:
        await client.aclose()
