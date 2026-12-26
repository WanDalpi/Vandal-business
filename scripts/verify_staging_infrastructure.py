"""Read-only live staging checks for PostgreSQL TLS and Upstash Redis TLS.

Upstash durability is provider-managed and cannot be proven through Redis OSS
AOF/RDB or CONFIG introspection. The GitHub Environment attestation is set only
after an operator verifies the provider-side controls documented in the runbook.
"""
import os
import sys

from redis import Redis
from sqlalchemy import create_engine, text

from app.security.transport import (
    application_environment,
    validate_database_transport,
    validate_redis_transport,
)


def verify_upstash_redis(redis_url: str, durability_attested: str) -> None:
    """Verify live TLS connectivity and require a separate provider-side attestation."""
    validate_redis_transport(redis_url)
    if durability_attested.strip().lower() != "true":
        raise RuntimeError(
            "Upstash durability is not attested. Verify paid plan, Durable Storage, "
            "Eviction disabled, and daily backups in the provider console; then set "
            "GitHub Environment variable STAGING_REDIS_DURABILITY_ATTESTED=true."
        )

    client = Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
        ssl_cert_reqs="required",
        ssl_check_hostname=True,
    )
    try:
        if client.ping() is not True:
            raise RuntimeError("Upstash Redis PING did not return PONG.")
        print("Upstash Redis TLS verified by live rediss:// connection; certificate and hostname verification required.")
        print("Upstash provider durability attestation present; see recorded provider-console evidence.")
    finally:
        client.close()


def main() -> int:
    if application_environment() != "staging":
        raise ValueError("This validation is restricted to APP_ENV=staging.")

    database_url = os.getenv("DATABASE_URL", "").strip()
    redis_url = os.getenv("REDIS_URL", "").strip()
    durability_attested = os.getenv("STAGING_REDIS_DURABILITY_ATTESTED", "")
    if not database_url or not redis_url:
        raise ValueError("Staging database and Redis secrets are required.")

    parsed = validate_database_transport(database_url)
    validate_redis_transport(redis_url)

    engine = create_engine(parsed, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            tls = connection.execute(
                text("SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
            ).one()
            if tls.ssl is not True or tls.version not in {"TLSv1.2", "TLSv1.3"}:
                raise RuntimeError("PostgreSQL connection did not negotiate verified TLS 1.2+.")
            print(f"PostgreSQL TLS verified: {tls.version}; cipher={tls.cipher}")
    finally:
        engine.dispose()

    verify_upstash_redis(redis_url, durability_attested)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as exc:
        print(f"Staging validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        print(f"Staging validation failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1)
