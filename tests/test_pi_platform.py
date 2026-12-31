import asyncio
import httpx
import pytest
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from uuid import uuid4

from app.services.pi_platform import PI_ME_URL, verify_pi_access_token


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeAsyncClient:
    response = None
    error = None
    calls = []

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url, headers):
        type(self).calls.append((url, headers))
        if type(self).error:
            raise type(self).error
        return type(self).response


@pytest.fixture(autouse=True)
def reset_fake_client(monkeypatch):
    FakeAsyncClient.calls = []
    FakeAsyncClient.error = None
    FakeAsyncClient.response = None
    monkeypatch.setattr("app.services.pi_platform.httpx.AsyncClient", FakeAsyncClient)


def test_verifies_token_against_fixed_pi_me_endpoint():
    FakeAsyncClient.response = FakeResponse(200, {"uid": "pi-uid-123", "username": "pioneer", "extra": "ignored"})
    user = asyncio.run(verify_pi_access_token("opaque-access-token"))
    assert user.uid == "pi-uid-123"
    assert user.username == "pioneer"
    assert FakeAsyncClient.calls == [
        (PI_ME_URL, {"Authorization": "Bearer opaque-access-token", "Accept": "application/json"})
    ]


def test_rejects_empty_or_oversized_token_without_network_call():
    for token in ("", "x" * 8193):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(verify_pi_access_token(token))
        assert exc.value.status_code == 401
    assert FakeAsyncClient.calls == []


def test_rejects_token_when_pi_returns_unauthorized():
    FakeAsyncClient.response = FakeResponse(401)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(verify_pi_access_token("bad-token"))
    assert exc.value.status_code == 401


def test_maps_upstream_failure_to_unavailable_without_leaking_details():
    FakeAsyncClient.response = FakeResponse(500, {"secret": "upstream detail"})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(verify_pi_access_token("opaque-access-token"))
    assert exc.value.status_code == 503
    assert "secret" not in exc.value.detail


def test_maps_timeout_to_retryable_unavailable():
    FakeAsyncClient.error = httpx.TimeoutException("private timeout detail")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(verify_pi_access_token("opaque-access-token"))
    assert exc.value.status_code == 503
    assert "private timeout detail" not in exc.value.detail


def test_rejects_malformed_success_response():
    FakeAsyncClient.response = FakeResponse(200, {"username": "missing-uid"})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(verify_pi_access_token("opaque-access-token"))
    assert exc.value.status_code == 502


def test_pi_verify_route_returns_identity_but_never_grants_workspace(monkeypatch):
    from app.main import app
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-verified", username="pioneer")

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    response = TestClient(app).post("/api/pi/auth/verify", json={"accessToken": "opaque-access-token"})
    assert response.status_code == 200
    assert response.json() == {
        "verified": True, "uid": "pi-uid-verified", "username": "pioneer",
        "workspace_access": False, "next_step": "account_linking_required",
    }


def test_pi_verify_route_rejects_unexpected_client_fields(monkeypatch):
    from app.main import app
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    response = TestClient(app).post("/api/pi/auth/verify", json={"accessToken": "opaque-access-token", "uid": "spoofed"})
    assert response.status_code == 422


def test_pi_link_requires_authenticated_vandal_identity(monkeypatch):
    from app.main import app
    from app.security.authorization import get_current_user
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    app.dependency_overrides.pop(get_current_user, None)
    response = TestClient(app).post("/api/pi/auth/link-intent")
    assert response.status_code == 401


def test_pi_link_request_rejects_client_supplied_identity_and_authorization_fields(monkeypatch):
    client, app, engine, _factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        response = client.post(
            "/api/pi/auth/link",
            json={"intent": "x" * 40, "accessToken": "opaque", "confirm": True, "uid": "spoofed", "role": "owner"},
        )
        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()
def _pi_link_test_client(monkeypatch):
    from app.main import app
    from app.db.models import Base, PiIdentityLink, PiIdentityLinkAuditEvent, User
    from app.db.session import get_db
    from app.security.authorization import get_current_user
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[User.__table__, PiIdentityLink.__table__, PiIdentityLinkAuditEvent.__table__])
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as seed:
        user = User(issuer="https://issuer.example/", subject="auth0|test-admin", status="active")
        seed.add(user)
        seed.commit()
        user_id = user.id

    def db_override():
        with factory() as session:
            yield session

    def user_override():
        with factory() as session:
            return session.get(User, user_id)

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[get_current_user] = user_override
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    return TestClient(app), app, engine, factory, get_db, get_current_user


def test_pi_identity_link_is_bound_to_authenticated_vandal_user_and_single_use(monkeypatch):
    from app.db.models import PiIdentityLinkAuditEvent
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-linked", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        status_before = client.get("/api/pi/auth/link-status")
        assert status_before.status_code == 200
        assert status_before.json() == {
            "linked": False,
            "workspace_access": False,
            "next_step": "link_pi_identity",
        }
        intent_response = client.post("/api/pi/auth/link-intent")
        assert intent_response.status_code == 200
        intent = intent_response.json()["intent"]

        linked = client.post(
            "/api/pi/auth/link",
            json={"intent": intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert linked.status_code == 200
        assert linked.json() == {
            "linked": True,
            "provider": "pi_network",
            "workspace_access": False,
            "next_step": "continue_with_authenticated_vandal_session",
        }
        status_after = client.get("/api/pi/auth/link-status")
        assert status_after.status_code == 200
        assert status_after.json() == {
            "linked": True,
            "workspace_access": False,
            "next_step": "continue_with_authenticated_vandal_session",
        }

        replay = client.post(
            "/api/pi/auth/link",
            json={"intent": intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert replay.status_code == 409
        with factory() as session:
            rows = session.query(__import__("app.db.models", fromlist=["PiIdentityLink"]).PiIdentityLink).all()
            assert len(rows) == 1
            assert rows[0].pi_uid == "pi-uid-linked"
            assert rows[0].token_hash != intent
            audit_rows = session.query(PiIdentityLinkAuditEvent).all()
            assert len(audit_rows) == 2
            assert all(event.user_id == rows[0].user_id for event in audit_rows)
            success_events = [event for event in audit_rows if event.event_type == "pi.identity.linked"]
            failure_events = [event for event in audit_rows if event.event_type == "pi.identity.link_failed"]
            assert len(success_events) == 1
            assert success_events[0].outcome == "success"
            assert success_events[0].details == {"provider": "pi_network"}
            assert len(failure_events) == 1
            assert failure_events[0].outcome == "failure"
            assert failure_events[0].details == {
                "provider": "pi_network",
                "reason_code": "link_rejected",
            }
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


def test_pi_link_requires_explicit_confirmation(monkeypatch):
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-confirm", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, _factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        intent_response = client.post("/api/pi/auth/link-intent")
        assert intent_response.status_code == 200
        response = client.post(
            "/api/pi/auth/link",
            json={"intent": intent_response.json()["intent"], "accessToken": "opaque-pi-token", "confirm": False},
        )
        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


def test_pi_app_uses_pi_only_sign_in_and_memory_only_vandal_session():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    index_html = (root / "pi_app" / "index.html").read_text(encoding="utf-8")
    app_js = (root / "pi_app" / "app.js").read_text(encoding="utf-8")
    main_py = (root / "app" / "main.py").read_text(encoding="utf-8")

    assert "https://sdk.minepi.com/pi-sdk.js" in index_html
    assert "cdn.auth0.com" not in index_html
    assert "Sign in with Pi" in index_html
    assert '"/api/pi/auth/session"' in app_js
    assert "state.sessionToken = result.access_token" in app_js
    assert "auth?.accessToken" in app_js
    assert "exchangePiAccessToken(accessToken)" in app_js
    assert "state.pendingPiAccessToken" not in app_js
    assert "state.auth" not in app_js
    assert "localStorage" not in app_js
    assert "frame-ancestors https://app-cdn.minepi.com" in main_py
    pi_csp = main_py.split('if is_pi_app:', 1)[1]
    assert "cdn.auth0.com" not in pi_csp
    assert "https://sdk.minepi.com" in pi_csp
    assert "function showPublicPreview()" in app_js
    assert "Public PiNet preview" in app_js
    assert "workspace.hidden = false" in app_js
    assert "piLogin.hidden = false" in app_js
    initialize_block = app_js.split("async function initialize() {", 1)[1].split("initialize();", 1)[0]
    assert "Pi.authenticate" not in initialize_block
    assert "Pi.signIn" in app_js
    assert "if (!state.piSignInReady)" in app_js
    assert "sdkOptions.sandbox = state.config.pi_sandbox !== false" in app_js
    assert "pi_oauth_state" in app_js
    assert "window.crypto.getRandomValues(stateBytes)" in app_js
    assert "history.replaceState(null, \"\", window.location.pathname)" in app_js
    assert "params.get(\"state\") !== expectedState" in app_js
    assert 'data-view="team"' in index_html
    assert 'id="team-nav"' in index_html
    assert 'id="show-pi-uid"' in index_html
    assert 'id="pi-invitation-form"' in index_html
    assert 'id="pi-accept-form"' in index_html
    assert '"/api/pi/auth/me"' in app_js
    assert '"/api/pi/invitations/accept"' in app_js
    assert '"/pi-invitations"' in app_js
    assert 'adminOption.disabled = selected.role !== "owner"' in app_js
    assert 'invitation_token' in app_js


def test_pi_link_rejection_writes_privacy_safe_failure_audit(monkeypatch):
    from app.db.models import PiIdentityLinkAuditEvent
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-failure-test", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        response = client.post(
            "/api/pi/auth/link",
            json={"intent": "x" * 40, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert response.status_code == 409
        with factory() as session:
            events = session.query(PiIdentityLinkAuditEvent).all()
            assert len(events) == 1
            event = events[0]
            assert event.event_type == "pi.identity.link_failed"
            assert event.outcome == "failure"
            assert event.details == {"provider": "pi_network", "reason_code": "link_rejected"}
            serialized = str(event.details)
            assert "opaque-pi-token" not in serialized
            assert "pi-uid-failure-test" not in serialized
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


def test_pi_link_rolls_back_when_audit_persistence_fails(monkeypatch):
    from app.db.models import PiIdentityLinkAuditEvent
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-audit-failure", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        intent_response = client.post("/api/pi/auth/link-intent")
        assert intent_response.status_code == 200
        intent = intent_response.json()["intent"]
        PiIdentityLinkAuditEvent.__table__.drop(engine)

        response = client.post(
            "/api/pi/auth/link",
            json={"intent": intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert response.status_code == 503
        with factory() as session:
            row = session.query(__import__("app.db.models", fromlist=["PiIdentityLink"]).PiIdentityLink).one()
            assert row.pi_uid is None
            assert row.linked_at is None
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


def test_pi_local_demo_is_deterministic_multilingual_and_network_free():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app_js = (root / "pi_app" / "app.js").read_text(encoding="utf-8")
    start = app_js.index('$("#draft-form").addEventListener("submit"')
    end = app_js.index("\n  async function initialize()", start)
    demo_handler = app_js[start:end]

    assert "const rules = [" in demo_handler
    assert 'category: "Order status"' in demo_handler
    assert 'category: "Invoice request"' in demo_handler
    assert 'category: "Complaint"' in demo_handler
    assert 'category: "Appointment"' in demo_handler
    assert ' : "General customer inquiry"' in demo_handler or '? match.category : "General customer inquiry"' in demo_handler
    for language in ("de", "pl", "en", "tr", "ar", "uk"):
        assert f"{language}:" in demo_handler
    assert "fetch(" not in demo_handler
    assert "XMLHttpRequest" not in demo_handler
    assert "WebSocket" not in demo_handler
    assert "localStorage" not in demo_handler
    assert "sessionStorage" not in demo_handler
    assert "indexedDB" not in demo_handler
    assert "SIMULATED AI OUTPUT · LOCAL ONLY" in (root / "pi_app" / "index.html").read_text(encoding="utf-8")



def test_pi_link_intent_cannot_be_used_by_a_different_vandal_user(monkeypatch):
    from app.db.models import PiIdentityLink, User
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-cross-user", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        intent_response = client.post("/api/pi/auth/link-intent")
        assert intent_response.status_code == 200
        intent = intent_response.json()["intent"]
        with factory() as session:
            other_user = User(issuer="https://issuer.example/", subject="auth0|other-user", status="active")
            session.add(other_user)
            session.commit()
            other_user_id = other_user.id

        app.dependency_overrides[get_current_user] = lambda: _load_test_user(factory, other_user_id)
        response = client.post(
            "/api/pi/auth/link",
            json={"intent": intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert response.status_code == 409
        with factory() as session:
            row = session.query(PiIdentityLink).one()
            assert row.pi_uid is None
            assert row.consumed_at is None
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()


def _load_test_user(factory, user_id):
    from app.db.models import User
    with factory() as session:
        return session.get(User, user_id)


def test_pi_link_rejects_expired_intent(monkeypatch):
    from app.db.models import PiIdentityLink
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-expired-intent", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        intent_response = client.post("/api/pi/auth/link-intent")
        assert intent_response.status_code == 200
        intent = intent_response.json()["intent"]
        with factory() as session:
            row = session.query(PiIdentityLink).one()
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            session.commit()

        response = client.post(
            "/api/pi/auth/link",
            json={"intent": intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert response.status_code == 409
        with factory() as session:
            row = session.query(PiIdentityLink).one()
            assert row.pi_uid is None
            assert row.consumed_at is None
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()



def test_pi_uid_already_linked_to_another_vandal_user_is_rejected(monkeypatch):
    from app.db.models import PiIdentityLink, User
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-already-owned", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    client, app, engine, factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        first_intent = client.post("/api/pi/auth/link-intent").json()["intent"]
        first_link = client.post(
            "/api/pi/auth/link",
            json={"intent": first_intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert first_link.status_code == 200

        with factory() as session:
            other_user = User(issuer="https://issuer.example/", subject="auth0|second-user", status="active")
            session.add(other_user)
            session.commit()
            other_user_id = other_user.id
        app.dependency_overrides[get_current_user] = lambda: _load_test_user(factory, other_user_id)

        second_intent = client.post("/api/pi/auth/link-intent").json()["intent"]
        second_link = client.post(
            "/api/pi/auth/link",
            json={"intent": second_intent, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert second_link.status_code == 409
        assert second_link.json()["detail"] == "This Pi identity cannot be linked to this account."
        with factory() as session:
            rows = session.query(PiIdentityLink).order_by(PiIdentityLink.created_at).all()
            assert len(rows) == 2
            assert rows[0].pi_uid == "pi-uid-already-owned"
            assert rows[1].pi_uid is None
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()



def test_pi_failure_audit_restores_authenticated_rls_context(monkeypatch):
    from app.services.pi_platform import PiVerifiedUser

    async def verified(_token):
        return PiVerifiedUser(uid="pi-uid-rls-audit", username="pioneer")

    restored_user_ids = []
    def restore_context(_db, user):
        restored_user_ids.append(user.id)

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    monkeypatch.setattr("app.routers.pi_auth.restore_authenticated_user_context", restore_context)
    client, app, engine, _factory, get_db, get_current_user = _pi_link_test_client(monkeypatch)
    try:
        response = client.post(
            "/api/pi/auth/link",
            json={"intent": "x" * 40, "accessToken": "opaque-pi-token", "confirm": True},
        )
        assert response.status_code == 409
        assert len(restored_user_ids) == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()



def test_pi_ui_exchanges_provider_token_and_does_not_persist_it():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app_js = (root / "pi_app" / "app.js").read_text(encoding="utf-8")
    assert 'fetch("/api/pi/auth/session"' in app_js
    assert "state.sessionToken = result.access_token" in app_js
    assert "state.pendingPiAccessToken" not in app_js
    assert "localStorage" not in app_js
    assert 'payment?.identifier' not in app_js
    assert 'console.warn("Incomplete Pi payment' not in app_js


def test_pi_live_ai_feature_flag_is_disabled_by_default_and_explicitly_opt_in(monkeypatch):
    from app.routers.profile import public_config

    monkeypatch.delenv("PI_APP_LIVE_AI_ENABLED", raising=False)
    assert public_config()["pi_live_ai_enabled"] is False
    monkeypatch.setenv("PI_APP_LIVE_AI_ENABLED", "true")
    assert public_config()["pi_live_ai_enabled"] is True
    monkeypatch.setenv("PI_APP_LIVE_AI_ENABLED", "1")
    assert public_config()["pi_live_ai_enabled"] is True
    monkeypatch.setenv("PI_APP_LIVE_AI_ENABLED", "yes")
    assert public_config()["pi_live_ai_enabled"] is False


def test_pi_ui_live_ai_requires_operator_flag_and_company_selection():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app_js = (root / "pi_app" / "app.js").read_text(encoding="utf-8")
    html = (root / "pi_app" / "index.html").read_text(encoding="utf-8")
    assert "state.piLiveAiEnabled = state.config.pi_live_ai_enabled === true" in app_js
    assert "if (!state.piLiveAiEnabled || !companySelect.value || !state.sessionToken) return" in app_js
    assert 'vandalApi("/api/me/companies", token)' in app_js
    assert 'vandalApi("/api/draft-reply", token' in app_js
    assert "PI_APP_LIVE_AI_ENABLED" in html
    assert 'id="company-select"' in html
    assert 'id="live-draft-submit"' in html


def test_pi_live_draft_displays_approved_sources_and_quality_review_safely():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app_js = (root / "pi_app" / "app.js").read_text(encoding="utf-8")
    html = (root / "pi_app" / "index.html").read_text(encoding="utf-8")
    assert 'id="draft-evidence"' in html
    assert 'id="draft-quality"' in html
    assert "result.knowledge_sources" in app_js
    assert "source.excerpt" in app_js
    assert "result.answer_quality_review || result.decision_quality_review" in app_js
    assert "quality.issues" in app_js
    assert "quality.warnings" in app_js
    assert "item.textContent" in app_js
    assert 'Local demo only — no company sources or quality review were used.' in app_js
