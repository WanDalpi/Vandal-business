import asyncio
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import (
    AuditEvent,
    Base,
    Company,
    IntegrationConnection,
    IntegrationCredential,
    Membership,
    User,
)
from app.db.session import get_db
from app.main import app
from app.routers import integrations
from app.security.authorization import ROLE_PERMISSIONS
from app.security.integration_crypto import (
    IntegrationEncryptionUnavailable,
    decrypt_secret,
    encrypt_secret,
)


def test_oauth_requests_only_currently_used_read_scopes():
    google_scopes = set(integrations.PROVIDERS["google"]["scopes"])
    microsoft_scopes = set(integrations.PROVIDERS["microsoft"]["scopes"])
    assert "https://www.googleapis.com/auth/calendar.readonly" not in google_scopes
    assert "Calendars.Read" not in microsoft_scopes
    assert "https://www.googleapis.com/auth/gmail.readonly" in google_scopes
    assert "Mail.Read" in microsoft_scopes


def test_integration_tokens_are_authenticated_encrypted_and_never_plaintext(monkeypatch):
    monkeypatch.setenv("INTEGRATION_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    secret = "provider-access-token-do-not-log"
    encrypted = encrypt_secret(secret)
    assert secret.encode() not in encrypted
    assert decrypt_secret(encrypted) == secret


def test_integration_encryption_fails_closed_without_key(monkeypatch):
    monkeypatch.delenv("INTEGRATION_TOKEN_ENCRYPTION_KEY", raising=False)
    with pytest.raises(IntegrationEncryptionUnavailable):
        encrypt_secret("must-not-fall-back-to-plaintext")


def test_integration_encryption_rejects_invalid_key(monkeypatch):
    monkeypatch.setenv("INTEGRATION_TOKEN_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(IntegrationEncryptionUnavailable):
        encrypt_secret("secret")


def test_pkce_challenge_uses_s256():
    verifier = "a" * 64
    import base64
    import hashlib

    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert integrations._pkce_challenge(verifier) == expected


class FakeProviderResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


class FakeProviderClient:
    def __init__(self, *args, **kwargs):
        self.token_request = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, *, data, headers):
        self.token_request = data
        assert data["grant_type"] == "authorization_code"
        assert data["code_verifier"]
        assert data["redirect_uri"].endswith("/api/integrations/google/callback")
        return FakeProviderResponse(
            {
                "access_token": "provider-access-secret",
                "refresh_token": "provider-refresh-secret",
                "expires_in": 3600,
                "scope": "openid email profile https://www.googleapis.com/auth/gmail.readonly",
            }
        )

    async def get(self, url, *, headers):
        assert headers["Authorization"] == "Bearer provider-access-secret"
        return FakeProviderResponse({"sub": "google-user-123", "email": "owner@example.test"})


@pytest.fixture
def integration_app(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        company = Company(
            company_name="Integration Test GmbH",
            industry="Services",
            services=[],
            service_area="Berlin",
            confirmed_facts={},
        )
        user = User(
            issuer="https://issuer.example/",
            subject="auth0|integration-test",
            status="active",
        )
        db.add_all([company, user])
        db.flush()
        db.add(Membership(user_id=user.id, company_id=company.id, role="owner", is_active=True))
        db.commit()
        company_id, user_id = company.id, user.id
        current_user = db.get(User, user_id)

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[integrations.get_current_user] = lambda: current_user
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("VANDAL_PUBLIC_CLIENT_ID", raising=False)
    monkeypatch.setenv("INTEGRATION_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "google-client-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "google-client-secret")
    monkeypatch.setenv(
        "GOOGLE_OAUTH_REDIRECT_URI",
        "https://vandal.example/api/integrations/google/callback",
    )
    monkeypatch.setattr(integrations.httpx, "AsyncClient", FakeProviderClient)

    with TestClient(app) as client:
        yield client, company_id, factory
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_google_oauth_connect_stores_encrypted_tokens_and_hides_secrets(integration_app, monkeypatch):
    monkeypatch.delenv("VANDAL_PUBLIC_CLIENT_ID", raising=False)
    client, company_id, factory = integration_app
    started = client.post(f"/api/companies/{company_id}/integrations/google/authorize", follow_redirects=False)
    assert started.status_code == 303
    location = started.headers["location"]
    query = parse_qs(urlparse(location).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"][0].find("gmail.readonly") >= 0
    state = query["state"][0]

    callback = client.get(
        f"/api/integrations/google/callback?code=mock-code&state={state}",
        follow_redirects=False,
    )
    assert callback.status_code == 200
    assert callback.json()["status"] == "connected"

    listed = client.get(f"/api/companies/{company_id}/integrations")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["display_name"] == "owner@example.test"
    assert "provider-access-secret" not in listed.text
    assert "provider-refresh-secret" not in listed.text
    assert "encrypted_access_token" not in listed.text

    with factory() as db:
        connection = db.scalar(select(IntegrationConnection))
        credential = db.get(IntegrationCredential, connection.id)
        assert credential is not None
        assert b"provider-access-secret" not in credential.encrypted_access_token
        assert b"provider-refresh-secret" not in credential.encrypted_refresh_token
        assert decrypt_secret(credential.encrypted_access_token) == "provider-access-secret"
        assert decrypt_secret(credential.encrypted_refresh_token) == "provider-refresh-secret"
        audit = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "integration.connected"))
        assert audit is not None
        assert "token" not in str(audit.details).lower()


def test_google_oauth_callback_rejects_state_replay(integration_app):
    client, company_id, _factory = integration_app
    started = client.post(f"/api/companies/{company_id}/integrations/google/authorize", follow_redirects=False)
    state = parse_qs(urlparse(started.headers["location"]).query)["state"][0]
    first = client.get(f"/api/integrations/google/callback?code=mock-code&state={state}")
    assert first.status_code == 200
    replay = client.get(f"/api/integrations/google/callback?code=mock-code&state={state}")
    assert replay.status_code == 400


def test_disconnect_deletes_local_credentials(integration_app):
    client, company_id, factory = integration_app
    started = client.post(f"/api/companies/{company_id}/integrations/google/authorize", follow_redirects=False)
    state = parse_qs(urlparse(started.headers["location"]).query)["state"][0]
    assert client.get(f"/api/integrations/google/callback?code=mock-code&state={state}").status_code == 200

    connection = client.get(f"/api/companies/{company_id}/integrations").json()[0]
    disconnected = client.delete(
        f"/api/companies/{company_id}/integrations/{connection['id']}"
    )
    assert disconnected.status_code == 204
    assert client.get(f"/api/companies/{company_id}/integrations").json()[0]["status"] == "disconnected"
    with factory() as db:
        assert db.get(IntegrationCredential, __import__("uuid").UUID(connection["id"])) is None



def test_only_company_owners_and_admins_can_manage_integrations():
    assert "integration:manage" in ROLE_PERMISSIONS["owner"]
    assert "integration:manage" in ROLE_PERMISSIONS["admin"]
    assert "integration:manage" not in ROLE_PERMISSIONS["employee"]
    assert "integration:data:read" in ROLE_PERMISSIONS["owner"]
    assert "integration:data:read" in ROLE_PERMISSIONS["admin"]
    assert "integration:data:read" not in ROLE_PERMISSIONS["employee"]
    assert "integration:read" in ROLE_PERMISSIONS["employee"]


def test_google_oauth_callback_returns_to_dashboard_when_spa_is_configured(integration_app, monkeypatch):
    client, company_id, _factory = integration_app
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "public-spa-client")
    started = client.post(
        f"/api/companies/{company_id}/integrations/google/authorize",
        follow_redirects=False,
    )
    query = parse_qs(urlparse(started.headers["location"]).query)
    state = query["state"][0]

    callback = client.get(
        f"/api/integrations/google/callback?code=mock-code&state={state}",
        follow_redirects=False,
    )

    assert callback.status_code == 303
    assert callback.headers["location"] == "/app?connected=google"
    assert "vandal_integration_oauth=" in callback.headers.get("set-cookie", "")
