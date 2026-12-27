"""Narrow, read-only Auth0 Management API client for the VANDAL bridge.

This module deliberately exposes allowlisted metadata only. It has no generic
request method and every Management API operation is an HTTP GET.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx


class Auth0BridgeError(RuntimeError):
    """Safe-to-display bridge error; never contains response bodies or secrets."""


class Auth0ReadOnlyClient:
    def __init__(
        self,
        *,
        domain: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        timeout: float = 8.0,
        transport: httpx.BaseTransport | None = None,
        token_auth_method: str | None = None,
        management_scopes: str | None = None,
    ) -> None:
        raw_domain = (domain or os.getenv("AUTH0_BRIDGE_DOMAIN", "")).strip()
        self.client_id = client_id or os.getenv("AUTH0_BRIDGE_CLIENT_ID", "")
        self.client_secret = client_secret or os.getenv("AUTH0_BRIDGE_CLIENT_SECRET", "")
        if not raw_domain or not self.client_id or not self.client_secret:
            raise Auth0BridgeError("Auth0 bridge configuration is incomplete.")
        if "://" in raw_domain or "/" in raw_domain or not re.fullmatch(
            r"[A-Za-z0-9.-]+", raw_domain
        ):
            raise Auth0BridgeError("Auth0 tenant domain configuration is invalid.")
        self.base_url = f"https://{raw_domain}"
        self.timeout = timeout
        self._transport = transport
        self.token_auth_method = (
            token_auth_method
            or os.getenv("AUTH0_BRIDGE_TOKEN_AUTH_METHOD", "client_secret_basic")
        ).strip()
        if self.token_auth_method not in {"client_secret_basic", "client_secret_post"}:
            raise Auth0BridgeError("Auth0 bridge token authentication method is invalid.")
        raw_scopes = management_scopes or os.getenv(
            "AUTH0_BRIDGE_MGMT_SCOPES",
            "read:clients read:resource_servers read:client_grants",
        )
        self.management_scopes = tuple(dict.fromkeys(raw_scopes.split()))
        allowed_scopes = {
            "read:clients", "read:resource_servers", "read:client_grants", "read:logs"
        }
        if not self.management_scopes or not set(self.management_scopes).issubset(allowed_scopes):
            raise Auth0BridgeError("Auth0 bridge Management API scopes are invalid.")

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self.timeout,
            transport=self._transport,
            follow_redirects=False,
            verify=True,
        )

    def _management_token(self) -> str:
        # The audience is fixed to this tenant's Management API. No caller can
        # supply a URL, audience, scope, or token endpoint.
        with self._client() as client:
            try:
                token_data = {
                    "grant_type": "client_credentials",
                    "audience": f"{self.base_url}/api/v2/",
                    "scope": " ".join(self.management_scopes),
                }
                token_auth = None
                if self.token_auth_method == "client_secret_basic":
                    token_auth = (self.client_id, self.client_secret)
                else:
                    token_data.update({
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                    })
                response = client.post(
                    f"{self.base_url}/oauth/token",
                    auth=token_auth,
                    data=token_data,
                )
            except httpx.HTTPError:
                raise Auth0BridgeError("Could not reach the Auth0 token endpoint.") from None
        if response.status_code != 200:
            raise Auth0BridgeError(
                f"Auth0 Management API authentication failed (HTTP {response.status_code})."
            )
        try:
            token = response.json().get("access_token")
        except (ValueError, AttributeError):
            token = None
        if not isinstance(token, str) or not token:
            raise Auth0BridgeError("Auth0 did not return a valid Management API token.")
        return token

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        token = self._management_token()
        with self._client() as client:
            try:
                response = client.get(
                    f"{self.base_url}/api/v2/{path.lstrip('/')}",
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError:
                raise Auth0BridgeError("Could not reach the Auth0 Management API.") from None
        if response.status_code != 200:
            raise Auth0BridgeError(
                f"Auth0 Management API read failed (HTTP {response.status_code})."
            )
        try:
            return response.json()
        except ValueError:
            raise Auth0BridgeError("Auth0 returned an unexpected response.") from None

    @staticmethod
    def _pick(source: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
        return {key: source[key] for key in keys if key in source}

    def get_application_summary(self, client_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", client_id or ""):
            raise Auth0BridgeError("Client ID format is invalid.")
        raw = self._get(f"clients/{quote(client_id, safe='')}")
        if not isinstance(raw, dict):
            raise Auth0BridgeError("Auth0 returned an unexpected application record.")
        return self._pick(
            raw,
            (
                "client_id", "name", "app_type", "grant_types",
                "token_endpoint_auth_method", "is_first_party",
            ),
        )

    def list_resource_servers(self) -> list[dict[str, Any]]:
        raw = self._get("resource-servers", {"per_page": 100, "page": 0, "include_totals": "false"})
        if not isinstance(raw, list):
            raise Auth0BridgeError("Auth0 returned an unexpected API list.")
        safe = []
        for item in raw:
            if isinstance(item, dict):
                safe.append(self._pick(item, (
                    "id", "name", "identifier", "signing_alg",
                    "token_lifetime", "token_lifetime_for_web",
                    "allow_offline_access", "skip_consent_for_verifiable_first_party_clients",
                )))
        return safe

    def list_client_grants(self, client_id: str) -> list[dict[str, Any]]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", client_id or ""):
            raise Auth0BridgeError("Client ID format is invalid.")
        raw = self._get("client-grants", {
            "client_id": client_id, "per_page": 100, "page": 0,
        })
        if not isinstance(raw, list):
            raise Auth0BridgeError("Auth0 returned an unexpected client grant list.")
        safe = []
        for item in raw:
            if isinstance(item, dict):
                safe.append(self._pick(item, ("id", "client_id", "audience", "scope")))
        return safe

    def list_recent_auth_events(
        self, client_id: str, since: str, *, limit: int = 20
    ) -> list[dict[str, Any]]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", client_id or ""):
            raise Auth0BridgeError("Client ID format is invalid.")
        if not 1 <= limit <= 50:
            raise Auth0BridgeError("Event limit must be between 1 and 50.")
        try:
            start = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError:
            raise Auth0BridgeError("Start time must be an ISO 8601 timestamp.") from None
        if start.tzinfo is None:
            raise Auth0BridgeError("Start time must include a timezone.")
        now = datetime.now(timezone.utc)
        if start > now or start < now - timedelta(days=7):
            raise Auth0BridgeError("Event search window must be within the last 7 days.")
        raw = self._get("logs", {
            "q": f'client_id:"{client_id}" AND date:[{start.astimezone(timezone.utc).isoformat()} TO *]',
            "sort": "date:-1", "per_page": limit,
        })
        if not isinstance(raw, list):
            raise Auth0BridgeError("Auth0 returned an unexpected event list.")
        safe = []
        for item in raw:
            if isinstance(item, dict):
                safe.append(self._pick(item, ("type", "date", "log_id", "client_id", "description")))
        # Description is free text and may contain PII; remove it from tool output.
        return [
            {key: value for key, value in event.items() if key != "description"}
            for event in safe
        ]
