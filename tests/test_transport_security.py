import pytest
from fastapi import HTTPException

from app.security.transport import (
    application_environment,
    validate_database_transport,
    validate_redis_transport,
)




@pytest.mark.parametrize("environment", ["staging", "production"])
def test_standard_provider_postgres_uri_is_pinned_to_psycopg3(monkeypatch, environment):
    monkeypatch.setenv("APP_ENV", environment)
    parsed = validate_database_transport(
        "postgresql://vandal:secret@db.example.test/vandal?sslmode=verify-full"
    )
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.query["sslmode"] == "verify-full"


def test_unsupported_database_driver_is_rejected(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    with pytest.raises(ValueError, match="psycopg 3"):
        validate_database_transport(
            "mysql+pymysql://vandal:secret@db.example.test/vandal?sslmode=verify-full"
        )


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployment_database_requires_hostname_verifying_tls(monkeypatch, environment):
    monkeypatch.setenv("APP_ENV", environment)
    url = "postgresql+psycopg://vandal:secret@db.example.test/vandal?sslmode=verify-full"
    parsed = validate_database_transport(url)
    assert parsed.query["sslmode"] == "verify-full"


@pytest.mark.parametrize(
    "query",
    ["", "?sslmode=disable", "?sslmode=prefer", "?sslmode=require", "?sslmode=verify-ca"],
)
@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployment_database_rejects_missing_or_weak_tls(monkeypatch, environment, query):
    monkeypatch.setenv("APP_ENV", environment)
    url = f"postgresql+psycopg://vandal:secret@db.example.test/vandal{query}"
    with pytest.raises(ValueError, match="sslmode=verify-full"):
        validate_database_transport(url)


def test_local_database_may_use_local_development_transport(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    parsed = validate_database_transport("postgresql+psycopg://vandal:test@localhost/vandal")
    assert parsed.host == "localhost"


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployment_redis_requires_tls_scheme(monkeypatch, environment):
    monkeypatch.setenv("APP_ENV", environment)
    assert validate_redis_transport("rediss://cache.example.test:6379/0").startswith("rediss://")
    with pytest.raises(ValueError, match="rediss://"):
        validate_redis_transport("redis://cache.example.test:6379/0")


def test_local_redis_may_use_plaintext_development_service(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    assert validate_redis_transport("redis://localhost:6379/0") == "redis://localhost:6379/0"


def test_unknown_application_environment_fails_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(ValueError, match="APP_ENV"):
        application_environment()


@pytest.mark.parametrize("url", ["", "rediss://", "https://cache.example.test"])
def test_redis_rejects_malformed_or_unsupported_urls(monkeypatch, url):
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(ValueError):
        validate_redis_transport(url)


def test_missing_application_environment_fails_closed(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(ValueError, match="APP_ENV"):
        application_environment()


def test_cached_redis_client_cannot_bypass_a_stricter_environment(monkeypatch):
    from app.security import rate_limit

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("REDIS_URL", "redis://cache.example.test:6379/0")
    monkeypatch.setattr(rate_limit, "_redis_client", None)
    monkeypatch.setattr(rate_limit, "_redis_client_url", None)
    monkeypatch.setattr(rate_limit.Redis, "from_url", lambda *args, **kwargs: object())

    rate_limit._get_redis()
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="rediss://"):
        rate_limit._get_redis()


def test_rediss_client_enables_certificate_and_hostname_verification(monkeypatch):
    from app.security import rate_limit

    captured = {}
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("REDIS_URL", "rediss://cache.example.test:6379/0")
    monkeypatch.setattr(rate_limit, "_redis_client", None)
    monkeypatch.setattr(rate_limit, "_redis_client_url", None)

    def fake_from_url(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(rate_limit.Redis, "from_url", fake_from_url)
    rate_limit._get_redis()

    assert captured["ssl_cert_reqs"] == "required"
    assert captured["ssl_check_hostname"] is True

def test_cached_database_session_factory_cannot_bypass_stricter_environment(monkeypatch):
    import app.db.session as db_session

    database_url = "postgresql+psycopg://vandal:test@db.example.test/vandal"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", database_url)
    db_session._session_factory.cache_clear()
    try:
        generator = db_session.get_db()
        next(generator)
        generator.close()

        monkeypatch.setenv("APP_ENV", "production")
        with pytest.raises(HTTPException) as exc:
            next(db_session.get_db())
        assert exc.value.status_code == 503
    finally:
        db_session._session_factory.cache_clear()


@pytest.mark.parametrize("url", ["rediss://cache.example.test:bad/0", "rediss://cache.example.test:70000/0"])
def test_redis_rejects_invalid_ports(monkeypatch, url):
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(ValueError, match="valid port"):
        validate_redis_transport(url)



def test_staging_database_engine_uses_system_ca_bundle(monkeypatch):
    import app.db.session as db_session

    captured = {}
    monkeypatch.setenv("APP_ENV", "staging")
    database_url = (
        "postgresql+psycopg://vandal:test@ep-example-pooler.c-10.eu-central-1.aws.neon.tech/"
        "neondb?sslmode=verify-full"
    )

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(db_session, "create_engine", fake_create_engine)
    db_session._session_factory.cache_clear()
    try:
        db_session._session_factory(database_url)
        assert captured["connect_args"]["connect_timeout"] == 5
        assert captured["connect_args"]["sslrootcert"] == (
            "/etc/ssl/certs/ca-certificates.crt"
        )
        assert captured["url"].query["sslmode"] == "verify-full"
    finally:
        db_session._session_factory.cache_clear()
