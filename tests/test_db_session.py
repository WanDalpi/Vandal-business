import pytest
from fastapi import HTTPException

from app.db.session import get_db


def test_database_session_fails_closed_when_url_is_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(HTTPException) as exc:
        next(get_db())
    assert exc.value.status_code == 503


def test_database_session_rejects_non_postgresql_driver(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///not-allowed.db")
    with pytest.raises(HTTPException) as exc:
        next(get_db())
    assert exc.value.status_code == 503
