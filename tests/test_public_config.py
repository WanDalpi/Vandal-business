import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def disable_rate_limiting(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")


def test_public_config_exposes_only_allowlisted_spa_client(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "https://login.example.test/")
    monkeypatch.setenv("OIDC_JWKS_URL", "https://login.example.test/.well-known/jwks.json")
    monkeypatch.setenv("OIDC_AUDIENCE", "https://api.example.test")
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "public-spa-client")
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "public-spa-client")

    response = client.get("/api/public-config")

    assert response.status_code == 200
    assert response.json() == {
        "issuer": "https://login.example.test",
        "domain": "login.example.test",
        "audience": "https://api.example.test",
        "client_id": "public-spa-client",
        "auth_configured": True,
    }


def test_public_config_hides_unapproved_client_and_audience(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "https://login.example.test/")
    monkeypatch.setenv("OIDC_JWKS_URL", "https://login.example.test/.well-known/jwks.json")
    monkeypatch.setenv("OIDC_AUDIENCE", "https://api.example.test")
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "unapproved-client")
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "public-spa-client")

    response = client.get("/api/public-config")

    assert response.status_code == 200
    assert response.json()["auth_configured"] is False
    assert response.json()["client_id"] == ""
    assert response.json()["audience"] == ""


def test_public_config_fails_closed_for_insecure_or_missing_jwks(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "https://login.example.test/")
    monkeypatch.setenv("OIDC_JWKS_URL", "http://login.example.test/.well-known/jwks.json")
    monkeypatch.setenv("OIDC_AUDIENCE", "https://api.example.test")
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "public-spa-client")
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "public-spa-client")

    response = client.get("/api/public-config")

    assert response.status_code == 200
    assert response.json()["auth_configured"] is False
    assert response.json()["audience"] == ""
    assert response.json()["client_id"] == ""
