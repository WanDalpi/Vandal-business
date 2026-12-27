from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from scripts import verify_staging_infrastructure as validation


def test_database_error_diagnostic_redacts_uri_credentials():
    original = RuntimeError(
        "could not connect to postgresql://admin:topsecret@db.example.test/app "
        "password=anothersecret"
    )
    error = OperationalError("SELECT 1", {}, original)

    diagnostic = validation._safe_database_error(error)

    assert "topsecret" not in diagnostic
    assert "anothersecret" not in diagnostic
    assert "[REDACTED]@" in diagnostic
    assert "password=[REDACTED]" in diagnostic
    assert "SQLSTATE=unavailable" in diagnostic


def test_staging_postgres_uses_system_ca_bundle_and_keeps_verify_full(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://user:secret@db.example.test/app?sslmode=verify-full",
    )
    monkeypatch.setenv("REDIS_URL", "rediss://cache.example.test:6379/0")
    captured = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, statement):
            return self

        def one(self):
            return SimpleNamespace(ssl=True, version="TLSv1.3", cipher="TLS_AES_256_GCM_SHA384")

    class FakeEngine:
        def connect(self):
            return FakeConnection()

        def dispose(self):
            captured["disposed"] = True

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeEngine()

    monkeypatch.setattr(validation, "create_engine", fake_create_engine)
    monkeypatch.setattr(validation, "verify_upstash_redis", lambda *args: None)

    assert validation.main() == 0

    assert captured["connect_args"]["sslrootcert"] == "/etc/ssl/certs/ca-certificates.crt"
    assert captured["connect_args"]["connect_timeout"] == 5
    assert captured["url"].query["sslmode"] == "verify-full"
    assert captured["disposed"] is True


def test_database_error_diagnostic_does_not_expose_plain_password_assignment():
    original = RuntimeError("connection rejected; password: super-secret-value")
    error = OperationalError("SELECT 1", {}, original)

    diagnostic = validation._safe_database_error(error)

    assert "super-secret-value" not in diagnostic
    assert "password: [REDACTED]" in diagnostic
