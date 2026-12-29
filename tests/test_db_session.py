import logging

import pytest
from fastapi import HTTPException

from app.db.session import get_db


def test_database_session_fails_closed_when_url_is_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(HTTPException) as exc:
        next(get_db())
    assert exc.value.status_code == 503


def test_database_session_rejects_non_postgresql_driver_without_logging_url(monkeypatch, caplog):
    secret_url = "sqlite:///private-database-path.db"
    monkeypatch.setenv("DATABASE_URL", secret_url)
    with caplog.at_level(logging.ERROR, logger="app.db.session"):
        with pytest.raises(HTTPException) as exc:
            next(get_db())
    assert exc.value.status_code == 503
    assert "database_transport_validation_failed" in caplog.text
    assert "ValueError" in caplog.text
    assert secret_url not in caplog.text
