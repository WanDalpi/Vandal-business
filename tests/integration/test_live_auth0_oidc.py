"""Live Auth0 RFC 9068 validation against an isolated non-production tenant.

The test obtains a short-lived M2M access token at runtime. It never prints,
persists, or includes the token or client secret in assertion messages.
"""
import asyncio
import os
from urllib.parse import urlsplit

import httpx
import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.security import token_revocation
from app.security.oidc import require_authenticated_operator
from app.security.rate_limit import close_rate_limit_client


@pytest.fixture(scope="module")
def auth0_access_token():
    issuer = os.getenv("OIDC_ISSUER", "").strip()
    audience = os.getenv("OIDC_AUDIENCE", "").strip()
    jwks_url = os.getenv("OIDC_JWKS_URL", "").strip()
    allowed_client_ids = {
        item.strip()
        for item in os.getenv("OIDC_ALLOWED_CLIENT_IDS", "").split(",")
        if item.strip()
    }
    client_id = os.getenv("AUTH0_CLIENT_ID", "").strip()
    client_secret = os.getenv("AUTH0_CLIENT_SECRET", "")

    if not all((issuer, audience, jwks_url, client_id, client_secret)):
        pytest.skip("Dedicated Auth0 non-production environment is not configured")

    assert client_id in allowed_client_ids, (
        "The test M2M client must be in OIDC_ALLOWED_CLIENT_IDS"
    )

    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        discovery_response = client.get(
            f"{issuer.rstrip('/')}/.well-known/openid-configuration"
        )
        discovery_response.raise_for_status()
        discovery = discovery_response.json()

        assert discovery.get("issuer") == issuer
        assert discovery.get("jwks_uri") == jwks_url

        issuer_parts = urlsplit(issuer)
        jwks_parts = urlsplit(jwks_url)
        token_parts = urlsplit(discovery.get("token_endpoint", ""))
        assert issuer_parts.scheme == "https" and issuer_parts.hostname
        assert jwks_parts.scheme == "https"
        assert jwks_parts.hostname == issuer_parts.hostname
        assert token_parts.scheme == "https"
        assert token_parts.hostname == issuer_parts.hostname
        assert token_parts.port in (None, 443)
        assert token_parts.username is None and token_parts.password is None
        assert not token_parts.query and not token_parts.fragment

        token_response = client.post(
            discovery["token_endpoint"],
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
                "audience": audience,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_response.is_error:
            # Report only Auth0's machine-readable OAuth error code. Never expose
            # the response body, client secret, or access token in CI logs.
            try:
                oauth_error = token_response.json().get("error", "")
            except ValueError:
                oauth_error = ""
            if not isinstance(oauth_error, str) or not oauth_error.isascii():
                oauth_error = ""
            safe_error = (
                oauth_error
                if oauth_error and all(
                    char.isalnum() or char in "._-" for char in oauth_error
                )
                else "unknown"
            )
            raise AssertionError(
                "Auth0 token endpoint rejected the M2M client "
                f"(HTTP {token_response.status_code}; OAuth error: {safe_error}). "
                "Check the M2M client credentials and token endpoint "
                "authentication method in the non-production configuration."
            ) from None
        token_payload = token_response.json()

    assert token_payload.get("token_type", "").lower() == "bearer"
    access_token = token_payload.get("access_token")
    assert isinstance(access_token, str) and access_token
    return access_token


def test_live_auth0_rfc9068_token_and_revocation_fail_closed(
    auth0_access_token, monkeypatch
):
    header = jwt.get_unverified_header(auth0_access_token)
    assert header.get("alg") == "RS256"
    assert header.get("typ", "").lower() in {"at+jwt", "application/at+jwt"}
    assert isinstance(header.get("kid"), str) and header["kid"].strip()

    async def exercise():
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=auth0_access_token,
        )
        claims = await require_authenticated_operator(credentials)

        assert claims["iss"] == os.environ["OIDC_ISSUER"]
        audience = os.environ["OIDC_AUDIENCE"]
        assert audience in (
            claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
        )
        assert claims["client_id"] == os.environ["AUTH0_CLIENT_ID"]
        assert claims["sub"]
        assert claims["jti"]

        malformed = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="not.a.valid.jwt",
        )
        with pytest.raises(HTTPException) as malformed_error:
            await require_authenticated_operator(malformed)
        assert malformed_error.value.status_code == 401

        # A real Redis write/read proves that a revoked (iss, jti) token is denied.
        await token_revocation.revoke_token(claims)
        with pytest.raises(HTTPException) as revoked_error:
            await require_authenticated_operator(credentials)
        assert revoked_error.value.status_code == 401

        # Simulate the shared revocation store becoming unavailable. Auth must fail closed.
        def unavailable_revocation_store():
            raise RuntimeError("simulated Redis outage")

        monkeypatch.setattr(
            token_revocation, "_get_redis", unavailable_revocation_store
        )
        with pytest.raises(HTTPException) as unavailable_error:
            await require_authenticated_operator(credentials)
        assert unavailable_error.value.status_code == 503

    async def exercise_and_cleanup():
        try:
            await exercise()
        finally:
            # Keep Redis cleanup on the same event loop that created its connections.
            await close_rate_limit_client()

    asyncio.run(exercise_and_cleanup())
