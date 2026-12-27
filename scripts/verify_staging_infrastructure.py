"""Read-only live staging checks for PostgreSQL TLS and Upstash Redis TLS.

Upstash persistence and eviction are provider-managed. They cannot be proven
through Redis OSS AOF/RDB or CONFIG introspection. A protected GitHub Environment
attestation records the owner's console verification; it is not an independent
provider API check.
"""
import os
import re
import sys

from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.security.transport import (
    application_environment,
    validate_database_transport,
    validate_redis_transport,
)


def _safe_database_error(exc: OperationalError) -> str:
    """Return actionable driver diagnostics without exposing connection secrets."""
    original = exc.orig
    detail = str(original)
    # Defensive redaction in case a driver includes a URI or password in its error.
    detail = re.sub(
        r"(?i)(postgres(?:ql)?(?:\+[^:/@]+)?://)[^@\s]+@",
        r"\1[REDACTED]@",
        detail,
    )
    detail = re.sub(
        r"(?i)(password\s*[=:]\s*)[^\s,;]+",
        r"\1[REDACTED]",
        detail,
    )
    sqlstate = getattr(original, "sqlstate", None) or "unavailable"
    return f"{type(original).__name__}; SQLSTATE={sqlstate}; detail={detail}"


def verify_database_runtime_role(connection) -> None:
    """Reject privileged database identities on the application connection."""
    role = connection.execute(
        text(
            """
            SELECT
                COALESCE(bool_or(
                    r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls
                ), false) AS has_privileged_role,
                EXISTS (
                    SELECT 1
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE pg_has_role(current_user, c.relowner, 'MEMBER')
                      AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                      AND c.relkind IN ('r', 'p')
                ) AS owns_application_tables
            FROM pg_roles AS r
            WHERE pg_has_role(current_user, r.oid, 'MEMBER')
            """
        )
    ).one()
    if role.has_privileged_role or role.owns_application_tables:
        raise RuntimeError(
            "Staging DATABASE_URL must use a least-privilege runtime role: "
            "no superuser, CREATEDB, CREATEROLE, BYPASSRLS, privileged role membership, "
            "or application-table ownership."
        )
    print("PostgreSQL runtime role is non-privileged and does not own application tables.")


def verify_upstash_redis(redis_url: str, durability_attested: str) -> None:
    """Verify live TLS connectivity and require provider-control attestation."""
    validate_redis_transport(redis_url)
    if durability_attested.strip().lower() != "true":
        raise RuntimeError(
            "Upstash staging controls are not attested. In the provider console, "
            "verify Durable Storage is active and Eviction is disabled; confirm "
            "Auto Upgrade is disabled to prevent unexpected charges. Then set "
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
        # The staging ACL intentionally omits PING. EVAL is already required by
        # the application's atomic rate limiter; this constant-only script is
        # read-only, touches no keys, and verifies the authenticated TLS session.
        probe = client.eval("return 1", 0)
        if probe != 1:
            raise RuntimeError("Upstash Redis ACL-compatible EVAL probe failed.")
        print("Upstash Redis TLS verified; certificate and hostname checks are required.")
        print("Upstash Redis ACL-compatible EVAL probe succeeded without accessing keys.")
        print("Provider persistence/eviction settings attested by the staging owner.")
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

    # GitHub-hosted Ubuntu runners do not provision ~/.postgresql/root.crt.
    # Use the OS CA bundle while retaining sslmode=verify-full, so libpq
    # validates both the certificate chain and the Neon hostname.
    engine = create_engine(
        parsed,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 5,
            "sslrootcert": "/etc/ssl/certs/ca-certificates.crt",
        },
    )
    try:
        try:
            with engine.connect() as connection:
                verify_database_runtime_role(connection)
                tls = connection.execute(
                    text("SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
                ).one()
                if tls.ssl is not True or tls.version not in {"TLSv1.2", "TLSv1.3"}:
                    raise RuntimeError("PostgreSQL connection did not negotiate verified TLS 1.2+.")
                print(f"PostgreSQL TLS verified: {tls.version}; cipher={tls.cipher}")
        except OperationalError as exc:
            print(f"PostgreSQL connection failed: {_safe_database_error(exc)}", file=sys.stderr)
            raise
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
    except OperationalError:
        # A sanitized driver diagnostic was emitted at the connection boundary.
        raise SystemExit(1)
    except Exception as exc:
        print(f"Staging validation failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1)
