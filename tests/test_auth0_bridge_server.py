import importlib


def test_server_builds_authenticated_streamable_http_app(monkeypatch):
    monkeypatch.setenv("AUTH0_BRIDGE_ISSUER", "https://tenant.eu.auth0.com/")
    monkeypatch.setenv("AUTH0_BRIDGE_API_AUDIENCE", "https://bridge.example.com/mcp")
    monkeypatch.setenv("AUTH0_BRIDGE_PUBLIC_URL", "https://bridge.example.com/mcp")
    monkeypatch.setenv("AUTH0_BRIDGE_ALLOWED_CLIENT_IDS", "chatgpt-client-id")
    monkeypatch.setenv("AUTH0_BRIDGE_MGMT_CLIENT_ID", "management-client-id")
    monkeypatch.setenv("AUTH0_BRIDGE_MGMT_CLIENT_SECRET", "test-only-secret")
    monkeypatch.setenv("AUTH0_BRIDGE_MGMT_TOKEN_AUTH_METHOD", "client_secret_basic")
    monkeypatch.setenv(
        "AUTH0_BRIDGE_MGMT_SCOPES",
        "read:clients read:resource_servers read:client_grants",
    )

    module = importlib.import_module("auth0_bridge.server")
    module = importlib.reload(module)

    assert module.app is not None
    assert module.create_server is not None


def test_server_fails_closed_when_required_configuration_is_missing(monkeypatch):
    import os
    import pytest

    for key in (
        "AUTH0_BRIDGE_ISSUER",
        "AUTH0_BRIDGE_API_AUDIENCE",
        "AUTH0_BRIDGE_PUBLIC_URL",
        "AUTH0_BRIDGE_ALLOWED_CLIENT_IDS",
        "AUTH0_BRIDGE_MGMT_CLIENT_ID",
        "AUTH0_BRIDGE_MGMT_CLIENT_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)

    import auth0_bridge.server as server

    with pytest.raises(RuntimeError):
        server.create_server()
