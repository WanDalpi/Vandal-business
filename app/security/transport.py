"""Deployment transport-security guardrails.

Local development may use loopback/plaintext services. Staging and production
must explicitly configure authenticated TLS for persistent data services.
"""
import os
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

_ALLOWED_ENVIRONMENTS = {"development", "test", "staging", "production"}
_TLS_REQUIRED_ENVIRONMENTS = {"staging", "production"}


def application_environment() -> str:
    configured = os.getenv("APP_ENV", "").strip()
    if not configured:
        raise ValueError("APP_ENV must be explicitly set to development, test, staging, or production.")
    environment = configured.lower()
    if environment not in _ALLOWED_ENVIRONMENTS:
        raise ValueError("APP_ENV must be development, test, staging, or production.")
    return environment


def validate_database_transport(database_url: str):
    """Parse the PostgreSQL URL and require hostname-verifying TLS in deployments."""
    url = make_url(database_url)
    # Neon and other PostgreSQL providers commonly issue the standard
    # postgresql:// URI. Pin SQLAlchemy to the installed psycopg 3 driver
    # rather than requiring users to manually rewrite provider connection URLs.
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise ValueError("DATABASE_URL must use PostgreSQL with the psycopg 3 driver.")
    if application_environment() in _TLS_REQUIRED_ENVIRONMENTS:
        sslmode = url.query.get("sslmode")
        if sslmode != "verify-full":
            raise ValueError(
                "DATABASE_URL must set sslmode=verify-full in staging and production."
            )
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
