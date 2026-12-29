"""Deployment transport-security guardrails.

Local development may use loopback/plaintext services. Staging and production
must explicitly configure authenticated TLS for persistent data services.
"""
import os
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

_ALLOWED_ENVIRONMENTS = {"development", "test", "staging", "production"}
_TLS_REQUIRED_ENVIRONMENTS = {"staging", "production"}


class TransportConfigurationError(ValueError):
    """Safe, machine-readable configuration failure; never contains secret values."""

    def __init__(self, reason_code: str):
        self.reason_code = reason_code
        super().__init__(reason_code)


def application_environment() -> str:
    configured = os.getenv("APP_ENV", "").strip()
    if not configured:
        raise TransportConfigurationError("app_env_missing")
    environment = configured.lower()
    if environment not in _ALLOWED_ENVIRONMENTS:
        raise TransportConfigurationError("app_env_invalid")
    return environment


def validate_database_transport(database_url: str):
    """Parse PostgreSQL URL and require hostname-verifying TLS in deployments."""
    try:
        url = make_url(database_url)
    except (ArgumentError, TypeError, ValueError):
        raise TransportConfigurationError("database_url_parse_failed") from None

    # Provider-standard postgresql:// URLs are pinned to psycopg 3.
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise TransportConfigurationError("database_driver_unsupported")

    if application_environment() in _TLS_REQUIRED_ENVIRONMENTS:
        if url.query.get("sslmode") != "verify-full":
            raise TransportConfigurationError("database_sslmode_not_verify_full")
    return url


def validate_redis_transport(redis_url: str) -> str:
    """Require a TLS Redis URL in staging/production; never rewrite user config."""
    parsed = urlsplit(redis_url)
    if not parsed.hostname:
        raise ValueError("REDIS_URL must include a valid host.")
    try:
        parsed.port
    except ValueError:
        raise ValueError("REDIS_URL must include a valid port.") from None
    if parsed.scheme.lower() not in {"redis", "rediss"}:
        raise ValueError("REDIS_URL must use redis:// or rediss://.")
    if application_environment() in _TLS_REQUIRED_ENVIRONMENTS and parsed.scheme.lower() != "rediss":
        raise ValueError("REDIS_URL must use rediss:// in staging and production.")
    return redis_url
