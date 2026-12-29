import logging
import os
from functools import lru_cache
from collections.abc import Generator

from fastapi import HTTPException, status
from sqlalchemy import create_engine
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from app.security.transport import TransportConfigurationError, validate_database_transport

logger = logging.getLogger(__name__)

_SYSTEM_CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"
_TLS_REQUIRED_ENVIRONMENTS = {"staging", "production"}


@lru_cache(maxsize=2)
def _session_factory(database_url: str):
    url = validate_database_transport(database_url)
    connect_args = {"connect_timeout": 5}
    if os.getenv("APP_ENV", "").strip().lower() in _TLS_REQUIRED_ENVIRONMENTS:
        # libpq otherwise looks for ~/.postgresql/root.crt on Render.
        # Keep verify-full in the URL and provide the OS trust store explicitly.
        connect_args["sslrootcert"] = _SYSTEM_CA_BUNDLE
    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args=connect_args,
    )
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account authorization is not configured.",
        )
    try:
        # Revalidate on every request even when the session factory is cached.
        validate_database_transport(database_url)
        factory = _session_factory(database_url)
    except (ArgumentError, ValueError, TypeError) as exc:
        # Emit only a fixed reason code and exception class, never the URL.
        reason = (
            exc.reason_code
            if isinstance(exc, TransportConfigurationError)
            else "database_url_validation_failed"
        )
        logger.error(
            "Database transport validation failed; reason=%s exception_type=%s",
            reason,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account authorization is not configured.",
        ) from None
    session = factory()
    try:
        yield session
    finally:
        session.close()
