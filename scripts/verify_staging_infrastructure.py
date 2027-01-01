"""Read-only live staging checks for PostgreSQL TLS and Upstash Redis TLS.

Upstash persistence and eviction are provider-managed. They cannot be proven
through Redis OSS AOF/RDB or CONFIG introspection. A protected GitHub Environment
attestation records the owner's console verification; it is not an independent
provider API check.
"""
import os
import re
import sys
from urllib.parse import urlsplit

from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.security.transport import (
    application_environment,
    validate_database_transport,
    validate_redis_transport,
)


def _normalized_hostname(host: str) -> str:
    """Normalize a hostname-only staging pin; reject URLs, ports, and paths."""
    value = host.strip().rstrip(".").lower()
    if not value or any(char in value for char in "/:@?#"):
        raise ValueError("Staging resource host pins must contain hostnames only.")
    return value


def verify_staging_resource_identity(
    database_url: str,
    migration_database_url: str,
    redis_url: str,
    expected_database_host: str,
    expected_redis_host: str,
    expected_migration_database_host: str | None = None,
) -> None:
    """Pin staging URLs to independently configured runtime, migration, and cache hosts."""
    expected_db = _normalized_hostname(expected_database_host)
    expected_migration_db = _normalized_hostname(
        expected_migration_database_host or expected_database_host
    )
    expected_cache = _normalized_hostname(expected_redis_host)
    runtime_db = validate_database_transport(database_url)
    migration_db = validate_database_transport(migration_database_url)
    redis_host = urlsplit(redis_url).hostname

    if not runtime_db.host or runtime_db.host.lower().rstrip(".") != expected_db:
        raise ValueError("DATABASE_URL host does not match STAGING_DATABASE_HOST.")
    if not migration_db.host or migration_db.host.lower().rstrip(".") != expected_migration_db:
        raise ValueError(
            "MIGRATION_DATABASE_URL host does not match STAGING_MIGRATION_DATABASE_HOST."
        )
    if not redis_host or redis_host.lower().rstrip(".") != expected_cache:
        raise ValueError("REDIS_URL host does not match STAGING_REDIS_HOST.")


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


def verify_client_postgres_tls(connection, label: str) -> None:
    """Verify an encrypted client socket; libpq enforces TLS 1.2+ and verify-full."""
    pgconn = connection.connection.driver_connection.pgconn
    ssl_in_use = bool(pgconn.ssl_in_use)
    if not ssl_in_use:
        raise RuntimeError(
            f"{label} client-side TLS verification failed: ssl_in_use=False; "
            "expected an encrypted connection with TLS 1.2+ minimum."
        )


def verify_neon_identity(connection, expected_project_id: str, expected_branch_id: str) -> None:
    """Fail closed unless this connection belongs to the explicitly approved Neon project and branch."""
    if not re.fullmatch(r"[a-z0-9-]{1,60}", expected_project_id):
        raise ValueError("STAGING_NEON_PROJECT_ID must be a valid Neon project ID.")
    if not re.fullmatch(r"br-[a-z0-9-]{1,57}", expected_branch_id):
        raise ValueError("STAGING_NEON_BRANCH_ID must be a valid Neon branch ID.")

    identity = connection.execute(
        text(
            """
            SELECT
                current_setting('neon.project_id', true) AS project_id,
                current_setting('neon.branch_id', true) AS branch_id
            """
        )
    ).one()
    if identity.project_id != expected_project_id or identity.branch_id != expected_branch_id:
        raise RuntimeError("Staging PostgreSQL Neon project/branch identity mismatch.")
    print("PostgreSQL Neon project and branch identity verified.")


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


def verify_database_migration_role(connection) -> None:
    """Require the dedicated, least-privilege Alembic identity and schema access."""
    role = connection.execute(
        text(
            """
            SELECT
                current_user AS role_name,
                r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls
                    AS has_privileged_attributes,
                COALESCE((
                    SELECT bool_or(
                        member.rolsuper OR member.rolcreatedb
                        OR member.rolcreaterole OR member.rolbypassrls
                    )
                    FROM pg_roles member
                    WHERE pg_has_role(current_user, member.oid, 'MEMBER')
                ), false) AS inherits_privileged_role,
                has_schema_privilege(current_user, 'public', 'USAGE')
                    AS has_schema_usage,
                has_schema_privilege(current_user, 'public', 'CREATE')
                    AS has_schema_create
            FROM pg_roles r
            WHERE r.rolname = current_user
            """
        )
    ).one()
    if role.role_name != "vandal_migrator":
        raise RuntimeError(
            "STAGING_MIGRATION_DATABASE_URL must authenticate as vandal_migrator."
        )
    if role.has_privileged_attributes or role.inherits_privileged_role:
        raise RuntimeError(
            "Staging migration role must not be superuser, CREATEDB, CREATEROLE, "
            "BYPASSRLS, or inherit a privileged role."
        )
    if not role.has_schema_usage or not role.has_schema_create:
        raise RuntimeError(
            "Staging migration role requires USAGE and CREATE on the application schema."
        )
    print("PostgreSQL migration role is vandal_migrator with restricted privileges.")


def verify_migration_database(
    migration_database_url: str, expected_project_id: str, expected_branch_id: str
) -> None:
    """Verify the separate Alembic connection without running migrations."""
    parsed = validate_database_transport(migration_database_url)
    engine = create_engine(
        parsed,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 5,
            "sslrootcert": "/etc/ssl/certs/ca-certificates.crt",
            "ssl_min_protocol_version": "TLSv1.2",
        },
    )
    try:
        try:
            with engine.connect() as connection:
                verify_neon_identity(connection, expected_project_id, expected_branch_id)
                verify_database_migration_role(connection)
                verify_client_postgres_tls(connection, "Migration PostgreSQL")
                print(
                    "PostgreSQL migration client TLS verified: TLS 1.2+ minimum enforced "
                    "by libpq; certificate chain and hostname verified by sslmode=verify-full."
                )
        except OperationalError as exc:
            print(
                f"PostgreSQL migration connection failed: {_safe_database_error(exc)}",
                file=sys.stderr,
            )
            raise
    finally:
        engine.dispose()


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
    migration_database_url = os.getenv("MIGRATION_DATABASE_URL", "").strip()
    durability_attested = os.getenv("STAGING_REDIS_DURABILITY_ATTESTED", "")
    expected_project_id = os.getenv("STAGING_NEON_PROJECT_ID", "").strip()
    expected_branch_id = os.getenv("STAGING_NEON_BRANCH_ID", "").strip()
    if not database_url or not migration_database_url or not redis_url:
        raise ValueError(
            "Staging runtime database, migration database, and Redis secrets are required."
        )
    if not expected_project_id or not expected_branch_id:
        raise ValueError(
            "STAGING_NEON_PROJECT_ID and STAGING_NEON_BRANCH_ID must identify the approved staging database."
        )

    expected_database_host = os.getenv("STAGING_DATABASE_HOST", "").strip()
    expected_migration_database_host = os.getenv(
        "STAGING_MIGRATION_DATABASE_HOST", ""
    ).strip()
    expected_redis_host = os.getenv("STAGING_REDIS_HOST", "").strip()
    if (
        not expected_database_host
        or not expected_migration_database_host
        or not expected_redis_host
    ):
        raise ValueError(
            "STAGING_DATABASE_HOST, STAGING_MIGRATION_DATABASE_HOST, and "
            "STAGING_REDIS_HOST must pin the dedicated staging resources."
        )
    verify_staging_resource_identity(
        database_url,
        migration_database_url,
        redis_url,
        expected_database_host,
        expected_redis_host,
        expected_migration_database_host,
    )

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
            "ssl_min_protocol_version": "TLSv1.2",
        },
    )
    try:
        try:
            with engine.connect() as connection:
                verify_neon_identity(connection, expected_project_id, expected_branch_id)
                verify_database_runtime_role(connection)
                verify_client_postgres_tls(connection, "Runtime PostgreSQL")
                print(
                    "PostgreSQL runtime client TLS verified: TLS 1.2+ minimum enforced "
                    "by libpq; certificate chain and hostname verified by sslmode=verify-full."
                )
        except OperationalError as exc:
            print(f"PostgreSQL connection failed: {_safe_database_error(exc)}", file=sys.stderr)
            raise
    finally:
        engine.dispose()

    verify_migration_database(migration_database_url, expected_project_id, expected_branch_id)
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
