"""Run one bounded, tenant-scoped scheduled retention cycle.

The database credential must be the dedicated vandal_retention_worker role.
It receives EXECUTE on one SECURITY DEFINER function and no table privileges.
"""
import json
import os
import sys

from sqlalchemy import create_engine, text

from app.security.transport import application_environment, validate_database_transport


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")
    return value


def main() -> int:
    environment = application_environment()
    if environment != "test":
        raise ValueError("Retention execution is locked to APP_ENV=test until synthetic-only validation is approved.")

    database_url = os.getenv("RETENTION_DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("RETENTION_DATABASE_URL is required.")
    url = validate_database_transport(database_url)
    if (url.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Retention worker is restricted to a local ephemeral PostgreSQL instance.")
    batch_size = _bounded_int("RETENTION_BATCH_SIZE", 100, 1, 500)
    max_batches = _bounded_int("RETENTION_MAX_BATCHES", 20, 1, 50)

    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )
    try:
        with engine.connect() as connection:
            login_role = connection.execute(text("SELECT session_user")).scalar_one()
            if login_role != "vandal_retention_worker":
                raise RuntimeError("RETENTION_DATABASE_URL must authenticate as vandal_retention_worker.")
            database_name = connection.execute(text("SELECT current_database()")).scalar_one()
            if "test" not in database_name.lower() and "synthetic" not in database_name.lower():
                raise RuntimeError("Retention is restricted to a database named test/synthetic.")
            synthetic_attestation = connection.execute(text(
                "SELECT shobj_description(oid, 'pg_database') "
                "FROM pg_database WHERE datname = current_database()"
            )).scalar_one_or_none()
            if synthetic_attestation != "VANDAL_SYNTHETIC_RETENTION_TEST_V1":
                raise RuntimeError("Retention requires an explicit synthetic-only database attestation.")

            acquired = connection.execute(
                text("SELECT pg_try_advisory_lock(7611, 14)")
            ).scalar_one()
            connection.commit()
            if not acquired:
                print("Retention worker skipped: another run holds the advisory lock.")
                return 0

            try:
                for batch_number in range(1, max_batches + 1):
                    result = connection.execute(
                        text(
                            "SELECT public.run_scheduled_conversation_retention(:batch_size)"
                        ),
                        {"batch_size": batch_size},
                    ).scalar_one()
                    connection.commit()

                    # Emit aggregate counts only. No tenant IDs, messages or facts.
                    safe_result = {
                        key: result.get(key)
                        for key in (
                            "companies_processed",
                            "companies_without_active_owner_or_admin",
                            "companies_skipped_dependency_guard",
                            "threads_deleted",
                            "messages_deleted",
                            "summaries_deleted",
                            "facts_deleted",
                            "has_more",
                        )
                    }
                    print(json.dumps({"batch": batch_number, **safe_result}, sort_keys=True))
                    if not result.get("has_more", False):
                        return 0

                raise RuntimeError(
                    "Retention still has expired records after the configured batch limit."
                )
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(7611, 14)"))
                connection.commit()
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as exc:
        print(f"Retention worker configuration/authorization failure: {exc}", file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        # Driver exceptions can embed connection metadata; never print them.
        print(f"Retention worker failed: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1)
