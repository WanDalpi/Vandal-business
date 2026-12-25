import os
from functools import lru_cache
from collections.abc import Generator

from fastapi import HTTPException, status
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from app.security.transport import validate_database_transport


@lru_cache(maxsize=2)
def _session_factory(database_url: str):
    url = validate_database_transport(database_url)
    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args={"connect_timeout": 5},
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
    except (ArgumentError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account authorization is not configured.",
        ) from None
    session = factory()
    try:
        yield session
    finally:
        session.close()
