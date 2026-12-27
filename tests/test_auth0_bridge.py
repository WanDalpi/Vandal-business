from datetime import datetime, timedelta, timezone

import httpx
import pytest

from auth0_bridge.client import Auth0BridgeError, Auth0ReadOnlyClient


def make_client(handler):
    return Auth0ReadOnlyClient(
        domain="example.eu.auth0.com",
        client_id="bridge-client",
        client_secret="do-not-print-this",
        transport=httpx.MockTransport(handler),
    )


def test_rejects_tenant_url_override():
    with pytest.raises(Auth0BridgeError):
        Auth0ReadOnlyClient(
            domain="https://attacker.example",
            client_id="id",
            client_secret="secret",
        )


def test_application_summary_drops_secrets_and_keys():
    def handler(request):
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "temporary-management-token"})
        return httpx.Response(200, json={
            "client_id": "app_123",
            "name": "VANDAL BUSINESS",
            "app_type": "non_interactive",
            "grant_types": ["client_credentials"],
            "token_endpoint_auth_method": "client_secret_post",
            "client_secret": "must-never-leak",
            "jwt_configuration": {"secret_encoded": "must-never-leak"},
        })

    result = make_client(handler).get_application_summary("app_123")
    assert result["client_id"] == "app_123"
    assert result["token_endpoint_auth_method"] == "client_secret_post"
    assert "client_secret" not in result
    assert "jwt_configuration" not in result
    assert "must-never-leak" not in repr(result)


def test_all_management_api_requests_are_get_and_fixed_to_tenant():
    methods = []

    def handler(request):
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "temporary-token"})
        methods.append(request.method)
        return httpx.Response(200, json=[])

    make_client(handler).list_resource_servers()
    assert methods == ["GET"]


def test_client_grants_are_filtered_to_safe_fields():
    def handler(request):
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "temporary-token"})
        return httpx.Response(200, json=[{
            "client_id": "app_123",
            "audience": "https://api.example",
            "scope": ["read:clients"],
            "client_secret": "never",
        }])

    result = make_client(handler).list_client_grants("app_123")
    assert result == [{
        "client_id": "app_123",
        "audience": "https://api.example",
        "scope": ["read:clients"],
    }]


def test_log_query_is_bounded_and_sensitive_description_is_removed():
    captured = {}
    def handler(request):
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "temporary-token"})
        captured.update(dict(request.url.params))
        return httpx.Response(200, json=[{
            "type": "f",
            "date": "2026-12-25T12:00:00Z",
            "log_id": "log_123",
            "client_id": "app_123",
            "description": "PII and arbitrary text",
            "ip": "192.0.2.1",
        }])

    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    result = make_client(handler).list_recent_auth_events("app_123", since)
    assert captured["sort"] == "date:-1"
    assert result == [{
        "type": "f",
        "date": "2026-12-25T12:00:00Z",
        "log_id": "log_123",
        "client_id": "app_123",
    }]


def test_rejects_unbounded_log_window():
    client = make_client(lambda request: httpx.Response(500))
    old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    with pytest.raises(Auth0BridgeError):
        client.list_recent_auth_events("app_123", old)


def test_management_auth_error_does_not_leak_response_body():
    def handler(request):
        return httpx.Response(401, text="secret value must not appear")

    with pytest.raises(Auth0BridgeError) as error:
        make_client(handler).list_resource_servers()
    assert "secret value" not in str(error.value)



def test_management_token_requests_only_explicit_read_scopes():
    from urllib.parse import parse_qs

    captured = {}
    def handler(request):
        captured.update(parse_qs(request.content.decode()))
        return httpx.Response(200, json={"access_token": "temporary-token"})

    client = Auth0ReadOnlyClient(
        domain="example.eu.auth0.com",
        client_id="bridge-client",
        client_secret="test-secret",
        management_scopes="read:clients read:client_grants",
        transport=httpx.MockTransport(handler),
    )
    assert client._management_token() == "temporary-token"
    assert captured["scope"] == ["read:clients read:client_grants"]


def test_management_client_rejects_write_scopes():
    with pytest.raises(Auth0BridgeError):
        Auth0ReadOnlyClient(
            domain="example.eu.auth0.com",
            client_id="bridge-client",
            client_secret="test-secret",
            management_scopes="read:clients update:clients",
        )
