from datetime import datetime, timedelta, timezone
from uuid import uuid4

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
from app.routers import agent as agent_module
from app.agent.company_tools import create_company_tool_broker
from app.agent.responses_orchestrator import AgentToolRunResult
from app.agent.tool_broker import ToolBroker
from app.routers import integrations
from app.security.integration_crypto import decrypt_secret, encrypt_secret


@pytest.fixture
def connected_app(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        company = Company(
            company_name="Read Search GmbH",
            industry="Services",
            services=[],
            service_area="Berlin",
            confirmed_facts={},
        )
        user = User(issuer="https://issuer.example/", subject="auth0|read-search", status="active")
        db.add_all([company, user])
        db.flush()
        db.add(Membership(user_id=user.id, company_id=company.id, role="owner", is_active=True))
        connection = IntegrationConnection(
            company_id=company.id,
            provider="google",
            provider_account_id="google-account-1",
            display_name="owner@example.test",
            granted_scopes=["https://www.googleapis.com/auth/gmail.readonly"],
            status="connected",
            authorized_by_user_id=user.id,
        )
        db.add(connection)
        db.flush()
        monkeypatch.setenv("INTEGRATION_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
        credential = IntegrationCredential(
            connection_id=connection.id,
            company_id=company.id,
            encrypted_access_token=encrypt_secret("old-access-token"),
            encrypted_refresh_token=encrypt_secret("old-refresh-token"),
            token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            key_version="v1",
        )
        db.add(credential)
        db.commit()
        company_id, user_id, connection_id = company.id, user.id, connection.id
        current_user = db.get(User, user_id)

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[integrations.get_current_user] = lambda: current_user
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setattr(
        integrations,
        "_provider_config",
        lambda _provider: integrations.ProviderConfig(
            client_id="client",
            client_secret="client-secret",
            redirect_uri="https://vandal.example/api/integrations/google/callback",
            authorization_endpoint="https://accounts.google.com/o/oauth2/v2/auth",
            token_endpoint="https://oauth2.googleapis.com/token",
            profile_endpoint="https://www.googleapis.com/oauth2/v3/userinfo",
            scopes=("openid", "email", "profile"),
        ),
    )
    with TestClient(app) as client:
        yield client, company_id, connection_id, factory
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_company_member_can_search_only_granted_google_mail_scope(connected_app, monkeypatch):
    client, company_id, connection_id, factory = connected_app

    async def fake_search(**kwargs):
        assert kwargs["provider"] == "google"
        assert kwargs["access_token"] == "old-access-token"
        assert kwargs["kind"] == "mail"
        assert kwargs["query"] == "invoice"
        assert kwargs["limit"] == 10
        return [{"id": "message-1", "subject": "Invoice"}]

    monkeypatch.setattr(integrations, "search_provider_data", fake_search)
    response = client.get(
        f"/api/companies/{company_id}/integrations/{connection_id}/search",
        params={"kind": "mail", "q": "invoice"},
    )

    assert response.status_code == 200
    assert response.json()["items"] == [{"id": "message-1", "subject": "Invoice"}]
    with factory() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "integration.data.read"))
        assert event is not None
        assert event.details == {"provider": "google", "capability": "mail", "result_count": 1}
        assert "invoice" not in str(event.details)


def test_company_cannot_read_another_company_connection(connected_app, monkeypatch):
    client, _company_id, connection_id, _factory = connected_app
    foreign_company_id = uuid4()
    response = client.get(
        f"/api/companies/{foreign_company_id}/integrations/{connection_id}/search",
        params={"kind": "mail", "q": "invoice"},
    )
    assert response.status_code == 404


def test_search_rejects_capability_without_granted_scope(connected_app, monkeypatch):
    client, company_id, connection_id, factory = connected_app
    with factory() as db:
        connection = db.get(IntegrationConnection, connection_id)
        connection.granted_scopes = ["openid", "email"]
        db.commit()

    response = client.get(
        f"/api/companies/{company_id}/integrations/{connection_id}/search",
        params={"kind": "mail", "q": "invoice"},
    )
    assert response.status_code == 403


def test_expired_access_token_is_refreshed_and_encrypted(connected_app, monkeypatch):
    client, company_id, connection_id, factory = connected_app
    with factory() as db:
        credential = db.get(IntegrationCredential, connection_id)
        credential.token_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    class RefreshResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "access_token": "new-access-token",
                "refresh_token": "rotated-refresh-token",
                "expires_in": 3600,
            }

    class RefreshClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, *, data, headers):
            assert url == "https://oauth2.googleapis.com/token"
            assert data["grant_type"] == "refresh_token"
            assert data["refresh_token"] == "old-refresh-token"
            return RefreshResponse()

    async def fake_search(**kwargs):
        assert kwargs["access_token"] == "new-access-token"
        return []

    monkeypatch.setattr(integrations.httpx, "AsyncClient", RefreshClient)
    monkeypatch.setattr(integrations, "search_provider_data", fake_search)

    response = client.get(
        f"/api/companies/{company_id}/integrations/{connection_id}/search",
        params={"kind": "mail", "q": "invoice"},
    )
    assert response.status_code == 200
    with factory() as db:
        credential = db.get(IntegrationCredential, connection_id)
        assert decrypt_secret(credential.encrypted_access_token) == "new-access-token"
        assert decrypt_secret(credential.encrypted_refresh_token) == "rotated-refresh-token"


def test_employee_cannot_search_company_connected_data(connected_app):
    client, company_id, connection_id, factory = connected_app
    with factory() as db:
        membership = db.scalar(select(Membership).where(Membership.company_id == company_id))
        membership.role = "employee"
        db.commit()

    response = client.get(
        f"/api/companies/{company_id}/integrations/{connection_id}/search",
        params={"kind": "mail", "q": "invoice"},
    )
    assert response.status_code == 403


def test_connected_agent_uses_read_tools_and_returns_source_metadata(connected_app, monkeypatch):
    client, company_id, _connection_id, factory = connected_app
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    async def executor(_invocation):
        return {"items": []}

    broker = ToolBroker(capabilities={("google", "mail")}, executor=executor)
    monkeypatch.setattr(agent_module, "create_company_tool_broker", lambda **_kwargs: broker)
    monkeypatch.setattr(
        agent_module,
        "run_with_read_tools",
        lambda **_kwargs: AgentToolRunResult(
            output_text="Znalazłem fakturę od Example GmbH.",
            tool_results=(
                {
                    "provider": "google",
                    "kind": "mail",
                    "items": [{
                        "id": "message-1",
                        "subject": "Invoice Example GmbH",
                        "date": "2026-12-27",
                        "snippet": "Private message preview",
                        "web_url": "https://mail.example.test/message-1",
                    }],
                },
            ),
            tool_call_count=1,
        ),
    )
    monkeypatch.setattr(agent_module, "OpenAI", lambda **_kwargs: object())

    response = client.post(
        f"/api/companies/{company_id}/agent/ask",
        json={"question": "Znajdź ostatnią fakturę."},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["answer"] == "Znalazłem fakturę od Example GmbH."
    assert payload["tool_call_count"] == 1
    assert payload["requires_human_review"] is True
    assert payload["sources"] == [{
        "provider": "google",
        "kind": "mail",
        "id": "message-1",
        "label": "Invoice Example GmbH",
        "date": "2026-12-27",
        "web_url": "https://mail.example.test/message-1",
    }]
    with factory() as db:
        event = db.scalar(
            select(AuditEvent).where(AuditEvent.event_type == "agent.connected_data_answered")
        )
        assert event is not None
        assert event.details == {
            "tool_call_count": 1,
            "source_count": 1,
            "providers": ["google"],
        }
        assert "Private message preview" not in str(event.details)


def test_connected_agent_denies_employee_access(connected_app, monkeypatch):
    client, company_id, _connection_id, factory = connected_app
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    with factory() as db:
        membership = db.scalar(select(Membership).where(Membership.company_id == company_id))
        membership.role = "employee"
        db.commit()

    response = client.post(
        f"/api/companies/{company_id}/agent/ask",
        json={"question": "Search the mailbox."},
    )
    assert response.status_code == 403


def test_connected_agent_requires_at_least_one_supported_tool(connected_app, monkeypatch):
    client, company_id, _connection_id, _factory = connected_app
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    broker = ToolBroker(capabilities=set(), executor=lambda _call: None)
    monkeypatch.setattr(agent_module, "create_company_tool_broker", lambda **_kwargs: broker)
    monkeypatch.setattr(agent_module, "OpenAI", lambda **_kwargs: object())

    response = client.post(
        f"/api/companies/{company_id}/agent/ask",
        json={"question": "Search my mail."},
    )
    assert response.status_code == 409


def test_company_tool_broker_withholds_ambiguous_provider_accounts(connected_app):
    _client, company_id, _connection_id, factory = connected_app
    with factory() as db:
        user = db.scalar(select(User))
        broker = create_company_tool_broker(db=db, current_user=user, company_id=company_id)
        assert [tool["name"] for tool in broker.definitions] == ["search_google_mail"]

        db.add(
            IntegrationConnection(
                company_id=company_id,
                provider="google",
                provider_account_id="google-account-2",
                display_name="second@example.test",
                granted_scopes=["https://www.googleapis.com/auth/gmail.readonly"],
                status="connected",
                authorized_by_user_id=user.id,
            )
        )
        db.commit()

    with factory() as db:
        user = db.scalar(select(User))
        broker = create_company_tool_broker(db=db, current_user=user, company_id=company_id)
        assert broker.definitions == []


def test_public_ui_config_exposes_only_public_oidc_values(connected_app, monkeypatch):
    client, _company_id, _connection_id, _factory = connected_app
    monkeypatch.setenv("OIDC_ISSUER", "https://login.example.test/")
    monkeypatch.setenv("OIDC_JWKS_URL", "https://login.example.test/.well-known/jwks.json")
    monkeypatch.setenv("OIDC_AUDIENCE", "https://api.example.test")
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "public-spa-client")
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "public-spa-client")

    response = client.get("/api/public-config")

    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "issuer": "https://login.example.test",
        "domain": "login.example.test",
        "audience": "https://api.example.test",
        "client_id": "public-spa-client",
        "auth_configured": True,
        "pi_live_ai_enabled": False,
        "pi_signin_client_id": "",
        "pi_signin_redirect_uri": "",
        "pi_sandbox": True,
    }
    assert "client_secret" not in payload


def test_company_selector_returns_only_current_users_active_memberships(connected_app):
    client, company_id, _connection_id, _factory = connected_app

    response = client.get("/api/me/companies")

    assert response.status_code == 200
    assert response.json() == [{
        "id": str(company_id),
        "name": "Read Search GmbH",
        "role": "owner",
    }]


def test_ui_oauth_start_returns_json_url_and_http_only_state_cookie(connected_app, monkeypatch):
    client, company_id, _connection_id, _factory = connected_app
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

    response = client.post(
        f"/api/companies/{company_id}/integrations/google/authorize-url"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider"] == "google"
    assert payload["authorization_url"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    cookie = response.headers.get("set-cookie", "")
    assert "vandal_integration_oauth=" in cookie
    assert "httponly" in cookie.lower()
    assert "samesite=lax" in cookie.lower()
    assert "client-secret" not in response.text


def test_vandal_web_app_shell_is_same_origin_and_has_csp(connected_app):
    client, _company_id, _connection_id, _factory = connected_app

    response = client.get("/app")

    assert response.status_code == 200
    assert "VANDAL BUSINESS" in response.text
    assert response.headers["content-security-policy"].split(";")[1].strip() == "script-src 'self' https://cdn.auth0.com"
    assert response.headers["cache-control"] == "no-store"
    assert "VANDAL_PUBLIC_CLIENT_ID" not in response.text
