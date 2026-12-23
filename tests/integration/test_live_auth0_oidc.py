"""Opt-in live Auth0 test. Requires a dedicated non-production tenant/API.

The test deliberately obtains a short-lived M2M access token at runtime. It
never prints or persists the token or client secret.
"""
import os
import time

import jwt

import httpx
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.security.oidc import require_authenticated_operator


@pytest.fixture(scope="module")
def auth0_access_token():
    issuer = os.getenv("OIDC_ISSUER", "").strip()
    audience = os.getenv("OIDC_AUDIENCE", "").strip()
    jwks_url = os.getenv("OIDC_JWKS_URL", "").strip()
    client_id = os.getenv("AUTH0_CLIENT_ID", "").strip()
    client_secret = os.getenv("AUTH0_CLIENT_SECRET", "")

    if not all((issuer, audience, jwks_url, client_id, client_secret)):
        pytest.skip("Dedicated Auth0 non-production environment is not configured")

    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        discovery_response = client.get(
            f"{issuer.rstrip('/')}/.well-known/openid-configuration"
        )
        discovery_response.raise_for_status()
        discovery = discovery_response.json()

        assert discovery.get("issuer") == issuer
        assert discovery.get("jwks_uri") == jwks_url
        assert discovery.get("id_token_signing_alg_values_supported") is not None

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
        token_response.raise_for_status()
        token_payload = token_response.json()

    assert token_payload.get("token_type", "").lower() == "bearer"
    assert isinstance(token_payload.get("access_token"), str)
    assert token_payload["access_token"]
    return token_payload["access_token"]


def test_live_auth0_access_token_is_accepted(auth0_access_token):
    token_header = jwt.get_unverified_header(auth0_access_token)
    assert token_header.get("alg") == "RS256"
    assert token_header.get("kid")
    claims = require_authenticated_operator(
        HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=auth0_access_token
        )
    )
    assert claims["iss"] == os.environ["OIDC_ISSUER"]
    assert os.environ["OIDC_AUDIENCE"] in (
        claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
    )
    assert claims["sub"]


def test_malformed_bearer_token_is_rejected(auth0_access_token):
    with pytest.raises(HTTPException) as exc:
        require_authenticated_operator(
            HTTPAuthorizationCredentials(
                scheme="Bearer", credentials="not.a.valid.jwt"
            )
        )
    assert exc.value.status_code == 401


def test_removed_pre_rotation_key_is_rejected(auth0_access_token):
    """Optional second phase; provide an unexpired pre-rotation token only at runtime."""
    old_token = os.getenv("AUTH0_REVOKED_KEY_TOKEN", "").strip()
    if not old_token:
        pytest.skip("No ephemeral pre-rotation token supplied")

    old_claims = jwt.decode(
        old_token,
        options={"verify_signature": False, "verify_exp": False},
    )
    assert old_claims.get("exp", 0) > time.time() + 30, (
        "Pre-rotation token must still be unexpired; otherwise rejection "
        "would not prove that the old signing key was removed"
    )

    with pytest.raises(HTTPException) as exc:
        require_authenticated_operator(
            HTTPAuthorizationCredentials(
                scheme="Bearer", credentials=old_token
            )
        )
    assert exc.value.status_code == 401
