"""Shared Redis-backed JWT access-token revocation.

The denylist is keyed by the verified RFC 9068 (iss, jti) pair, never by the
raw bearer token or a token digest. Entries expire shortly after JWT exp.
"""
import hashlib
import logging
import math
import time
from collections.abc import Mapping
from typing import Any

from app.security.rate_limit import _get_redis

logger = logging.getLogger(__name__)

_CLOCK_SKEW_SECONDS = 30
_KEY_PREFIX = "vandal:auth:revoked:v1"


class TokenRevocationUnavailable(RuntimeError):
    """Raised when the shared revocation store cannot be consulted or updated."""


def _revocation_key(claims: Mapping[str, Any]) -> str:
    issuer = claims.get("iss")
    token_id = claims.get("jti")
    if not isinstance(issuer, str) or not issuer:
        raise ValueError("A verified issuer is required.")
    if not isinstance(token_id, str) or not token_id.strip():
        raise ValueError("A verified token ID is required.")
    issuer_hash = hashlib.sha256(issuer.encode("utf-8")).hexdigest()
    token_id_hash = hashlib.sha256(token_id.encode("utf-8")).hexdigest()
    return f"{_KEY_PREFIX}:{issuer_hash}:{token_id_hash}"


def _ttl_seconds(claims: Mapping[str, Any]) -> int:
    expires_at = claims.get("exp")
    if not isinstance(expires_at, (int, float)) or isinstance(expires_at, bool):
        raise ValueError("A verified expiration claim is required.")
    return max(math.ceil(float(expires_at) + _CLOCK_SKEW_SECONDS - time.time()), 1)


async def is_token_revoked(claims: Mapping[str, Any]) -> bool:
    """Check every authenticated request against the shared revocation store."""
    try:
        return bool(await _get_redis().exists(_revocation_key(claims)))
    except Exception as exc:
        # Never log exception text: Redis errors can contain connection details.
        logger.warning(
            "Token revocation lookup failed; exception_type=%s",
            type(exc).__name__,
        )
        raise TokenRevocationUnavailable("Token revocation store unavailable.") from None


async def revoke_token(claims: Mapping[str, Any]) -> None:
    """Revoke one verified access token until its expiry plus clock-skew allowance."""
    try:
        await _get_redis().set(
            _revocation_key(claims),
            "1",
            ex=_ttl_seconds(claims),
        )
    except Exception as exc:
        # Never log exception text: Redis errors can contain connection details.
        logger.warning(
            "Token revocation write failed; exception_type=%s",
            type(exc).__name__,
        )
        raise TokenRevocationUnavailable("Token revocation store unavailable.") from None
