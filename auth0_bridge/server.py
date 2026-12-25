"""Authenticated, read-only remote MCP surface for the Auth0 bridge."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from pydantic import AnyHttpUrl
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from auth0_bridge.auth import Auth0JWTVerifier
from auth0_bridge.client import Auth0ReadOnlyClient


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Required bridge setting is missing: {name}")
    return value


def create_server() -> MCPServer:
    issuer = _required("AUTH0_BRIDGE_ISSUER")
    audience = _required("AUTH0_BRIDGE_API_AUDIENCE")
    public_url = _required("AUTH0_BRIDGE_PUBLIC_URL")
    allowed_ids = {
        value.strip()
        for value in _required("AUTH0_BRIDGE_ALLOWED_CLIENT_IDS").split(",")
        if value.strip()
    }
    parsed_issuer = urlparse(issuer)
    parsed_public = urlparse(public_url)

    if (
        parsed_issuer.scheme != "https"
        or not parsed_issuer.hostname
        or not parsed_issuer.hostname.endswith(".auth0.com")
        or parsed_issuer.path != "/"
        or parsed_issuer.query
        or parsed_issuer.fragment
        or parsed_issuer.username
        or parsed_issuer.password
        or parsed_issuer.port
    ):
        raise RuntimeError(
            "AUTH0_BRIDGE_ISSUER must be a canonical HTTPS Auth0 tenant issuer."
        )
    if (
        parsed_public.scheme != "https"
        or not parsed_public.hostname
        or parsed_public.path != "/mcp"
        or parsed_public.query
        or parsed_public.fragment
        or parsed_public.username
        or parsed_public.password
        or parsed_public.port
    ):
        raise RuntimeError(
            "AUTH0_BRIDGE_PUBLIC_URL must be the canonical HTTPS /mcp URL."
        )
    if any(not item or len(item) > 128 for item in allowed_ids):
        raise RuntimeError("AUTH0_BRIDGE_ALLOWED_CLIENT_IDS contains an invalid entry.")
    if audience != public_url:
        raise RuntimeError(
            "AUTH0_BRIDGE_API_AUDIENCE must exactly match AUTH0_BRIDGE_PUBLIC_URL "
            "for Auth0's MCP resource-parameter profile."
        )

    verifier = Auth0JWTVerifier(
        issuer=issuer,
        audience=audience,
        allowed_client_ids=allowed_ids,
    )
    auth_settings = AuthSettings(
        issuer_url=AnyHttpUrl(issuer),
        resource_server_url=AnyHttpUrl(public_url),
        required_scopes=["auth0:read"],
        # Enforce the MCP resource/audience binding at the SDK boundary too.
        # The custom verifier independently validates the exact JWT audience.
        validate_token_resource=True,
    )
    mcp = MCPServer(
        "VANDAL Auth0 Read-only Bridge",
        version="0.1.0",
        instructions=(
            "Read-only diagnostics for the dedicated Auth0 non-production tenant. "
            "Never reveal or modify credentials, keys, or tenant settings."
        ),
        token_verifier=verifier,
        auth=auth_settings,
    )
    management = Auth0ReadOnlyClient(
        domain=parsed_issuer.hostname,
        client_id=_required("AUTH0_BRIDGE_MGMT_CLIENT_ID"),
        client_secret=_required("AUTH0_BRIDGE_MGMT_CLIENT_SECRET"),
        token_auth_method=os.getenv(
            "AUTH0_BRIDGE_MGMT_TOKEN_AUTH_METHOD", "client_secret_basic"
        ),
        management_scopes=os.getenv(
            "AUTH0_BRIDGE_MGMT_SCOPES",
            "read:clients read:resource_servers read:client_grants",
        ),
    )

    @mcp.tool()
    def auth0_get_application_summary(client_id: str) -> dict:
        """Read safe, non-secret settings for one Auth0 application by client ID."""
        return management.get_application_summary(client_id)

    @mcp.tool()
    def auth0_list_resource_servers() -> list[dict]:
        """List safe metadata for Auth0 APIs/resource servers in the dev tenant."""
        return management.list_resource_servers()

    @mcp.tool()
    def auth0_list_client_grants(client_id: str) -> list[dict]:
        """Read API audiences and scopes granted to one Auth0 application."""
        return management.list_client_grants(client_id)

    if "read:logs" in management.management_scopes:
        @mcp.tool()
        def auth0_list_recent_auth_events(
            client_id: str, since: str, limit: int = 20
        ) -> list[dict]:
            """Read redacted authentication event metadata from the last seven days."""
            return management.list_recent_auth_events(client_id, since, limit=limit)

    return mcp


# Required values are injected only by the isolated runtime's secret manager.
# Missing configuration prevents the ASGI application from starting.
public_host = urlparse(_required("AUTH0_BRIDGE_PUBLIC_URL")).hostname
if not public_host:
    raise RuntimeError("AUTH0_BRIDGE_PUBLIC_URL must include a valid host.")

app = create_server().streamable_http_app(
    json_response=True,
    stateless_http=True,
    host="0.0.0.0",
    max_request_body_size=1024 * 1024,
    transport_security=TransportSecuritySettings(
        allowed_hosts=[public_host, f"{public_host}:443"],
        allowed_origins=[],
    ),
)
