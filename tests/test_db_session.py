import logging

import pytest
from fastapi import HTTPException

from app.db.session import get_db
from app.security.transport import TransportConfigurationError, validate_database_transport


def test_database_session_fails_closed_when_url_is_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(HTTPException) as exc:
        next(get_db())
    assert exc.value.status_code == 503


@pytest.mark.parametrize(
    ("database_url", "app_env", "expected_reason"),
    [
        ("sqlite:///private-database-path.db", "staging", "database_driver_unsupported"),
        ("postgresql://user:secret@db.example/neondb", "staging", "database_sslmode_not_verify_full"),
        ("postgresql://user:secret@db.example/neondb?sslmode=verify-full", "", "app_env_missing"),
        ("postgresql://user:secret@db.example/neondb?sslmode=verify-full", "invalid", "app_env_invalid"),
    ],
)
def test_database_transport_reports_safe_reason_codes(database_url, app_env, expected_reason, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_ENV", app_env)
    with pytest.raises(TransportConfigurationError) as exc:
        validate_database_transport(database_url)
    assert exc.value.reason_code == expected_reason
    assert "secret" not in str(exc.value)


def test_database_session_logs_reason_without_connection_string(monkeypatch, caplog):
    secret_url = "sqlite:///private-database-path.db"
    monkeypatch.setenv("DATABASE_URL", secret_url)
    monkeypatch.setenv("APP_ENV", "staging")
    with caplog.at_level(logging.ERROR, logger="app.db.session"):
        with pytest.raises(HTTPException) as exc:
            next(get_db())
    assert exc.value.status_code == 503
    assert "database_driver_unsupported" in caplog.text
    assert secret_url not in caplog.text
