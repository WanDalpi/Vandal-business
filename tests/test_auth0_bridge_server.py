import importlib


def test_server_builds_authenticated_streamable_http_app(monkeypatch):
    monkeypatch.setenv("AUTH0_BRIDGE_ISSUER", "https://tenant.eu.auth0.com/")
    monkeypatch.setenv("AUTH0_BRIDGE_API_AUDIENCE", "https://bridge.example.com/mcp")
    monkeypatch.setenv("AUTH0_BRIDGE_PUBLIC_URL", "https://bridge.example.com/mcp")
    monkeypatch.setenv("AUTH0_BRIDGE_ALLOWED_CLIENT_IDS", "chatgpt-client-id")
    monkeypatch.setenv("AUTH0_BRIDGE_MGMT_CLIENT_ID", "management-client-id")
    monkeypatch.setenv("AUTH0_BRIDGE_MGMT_CLIENT_SECRET", "test-only-secret")
    monkeypatch.setenv("AUTH0_BRIDGE_MGMT_TOKEN_AUTH_METHOD", "client_secret_basic")

    module = importlib.import_module("auth0_bridge.server")
    assert module.app is not None
    assert module.create_server is not None
