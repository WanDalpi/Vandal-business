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
    from app.main import app
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    response = TestClient(app).post(
        "/api/pi/auth/link",
        json={"intent": "x" * 40, "accessToken": "opaque", "confirm": True, "uid": "spoofed", "role": "owner"},
    )
    assert response.status_code == 422
