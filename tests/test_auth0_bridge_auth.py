import asyncio
import pytest
from auth0_bridge.auth import Auth0JWTVerifier


class FakeSigningKey:
    key = "test-public-key"


class FakeJWKS:
    def get_signing_key_from_jwt(self, token):
        assert token == "signed.jwt.token"
        return FakeSigningKey()


def test_auth_verifier_accepts_only_expected_client_and_scope(monkeypatch):
    claims = {
        "iss": "https://tenant.eu.auth0.com/",
        "aud": "https://vandal-auth0-bridge",
        "exp": 2_000_000_000, "iat": 1_900_000_000,
        "sub": "auth0|operator", "azp": "chatgpt-oauth-client",
        "scope": "auth0:read",
    }
    def fake_decode(token, key, **kwargs):
        assert token == "signed.jwt.token"
        assert key == "test-public-key"
        assert kwargs["algorithms"] == ["RS256"]
        assert kwargs["audience"] == "https://vandal-auth0-bridge"
        assert kwargs["issuer"] == "https://tenant.eu.auth0.com/"
        return claims
    monkeypatch.setattr("auth0_bridge.auth.jwt.decode", fake_decode)
    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://vandal-auth0-bridge",
        allowed_client_ids={"chatgpt-oauth-client"}, jwks_client=FakeJWKS(),
    )
    result = asyncio.run(verifier.verify_token("signed.jwt.token"))
    assert result is not None
    assert result.client_id == "chatgpt-oauth-client"
    assert result.scopes == ["auth0:read"]
    assert result.subject == "auth0|operator"


@pytest.mark.parametrize("client,scope", [
    ("other-client", "auth0:read"),
    ("chatgpt-oauth-client", "openid profile"),
])
def test_auth_verifier_rejects_wrong_client_or_missing_scope(monkeypatch, client, scope):
    monkeypatch.setattr("auth0_bridge.auth.jwt.decode", lambda *a, **k: {
        "iss": "https://tenant.eu.auth0.com/",
        "aud": "https://vandal-auth0-bridge",
        "exp": 2_000_000_000, "iat": 1_900_000_000,
        "sub": "auth0|operator", "azp": client, "scope": scope,
    })
    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://vandal-auth0-bridge",
        allowed_client_ids={"chatgpt-oauth-client"}, jwks_client=FakeJWKS(),
    )
    assert asyncio.run(verifier.verify_token("signed.jwt.token")) is None


def test_auth_verifier_requires_allowlisted_client_ids():
    with pytest.raises(ValueError):
        Auth0JWTVerifier(
            issuer="https://tenant.eu.auth0.com/",
            audience="https://vandal-auth0-bridge",
            allowed_client_ids=set(), jwks_client=FakeJWKS(),
        )
