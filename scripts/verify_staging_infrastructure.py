"""Read-only live staging checks for PostgreSQL and Redis transport/durability."""
import os
import sys

from redis import Redis
from sqlalchemy import create_engine, text

from app.security.transport import (
    application_environment,
    validate_database_transport,
    validate_redis_transport,
)


def main() -> int:
    if application_environment() != "staging":
        raise ValueError("This validation is restricted to APP_ENV=staging.")

    database_url = os.getenv("DATABASE_URL", "").strip()
    redis_url = os.getenv("REDIS_URL", "").strip()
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
            raise RuntimeError("Redis PING did not return PONG.")
        memory = client.info("memory")
        persistence = client.info("persistence")
        policy = str(memory.get("maxmemory_policy", "")).lower()
        if policy != "noeviction":
            raise RuntimeError("Redis maxmemory-policy must be noeviction.")
        if int(persistence.get("aof_enabled", 0)) == 1:
            print("Redis persistence verified: AOF enabled")
        else:
            try:
                save_config = client.config_get("save").get("save", "")
            except Exception:
                raise RuntimeError(
                    "AOF is disabled and RDB save configuration is not readable; persistence cannot be verified."
                ) from None
            if not str(save_config).strip() or persistence.get("rdb_last_bgsave_status") != "ok":
                raise RuntimeError("Redis requires active RDB save configuration and a successful last snapshot.")
            print("Redis persistence verified: RDB snapshots")
        print(f"Redis TLS verified; maxmemory-policy={policy}; ping=ok")
    finally:
        client.close()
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
