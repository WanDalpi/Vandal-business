import asyncio

import pytest

from auth0_bridge.auth import Auth0JWTVerifier


class FakeSigningKey:
    key = "test-public-key"


class FakeJWKS:
    def get_signing_key_from_jwt(self, token):
        assert token == "signed.jwt.token"
        return FakeSigningKey()


def _fake_header(_token):
    return {"alg": "RS256", "typ": "at+jwt", "kid": "test-key"}


def test_auth_verifier_accepts_only_expected_client_and_scope(monkeypatch):
    claims = {
        "iss": "https://tenant.eu.auth0.com/",
        "aud": "https://vandal-auth0-bridge",
        "exp": 2_000_000_000,
        "iat": 1_900_000_000,
        "sub": "auth0|operator",
        "azp": "chatgpt-oauth-client",
        "scope": "auth0:read",
    }

    def fake_decode(token, key, **kwargs):
        assert token == "signed.jwt.token"
        assert key == "test-public-key"
        assert kwargs["algorithms"] == ["RS256"]
        assert kwargs["audience"] == "https://vandal-auth0-bridge"
        assert kwargs["issuer"] == "https://tenant.eu.auth0.com/"
        return claims

    monkeypatch.setattr("auth0_bridge.auth.jwt.get_unverified_header", _fake_header)
    monkeypatch.setattr("auth0_bridge.auth.jwt.decode", fake_decode)
    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://vandal-auth0-bridge",
        allowed_client_ids={"chatgpt-oauth-client"},
        jwks_client=FakeJWKS(),
    )
    result = asyncio.run(verifier.verify_token("signed.jwt.token"))
    assert result is not None
    assert result.client_id == "chatgpt-oauth-client"
    assert result.scopes == ["auth0:read"]
    assert result.subject == "auth0|operator"


@pytest.mark.parametrize(
    "client,scope",
    [
        ("other-client", "auth0:read"),
        ("chatgpt-oauth-client", "openid profile"),
    ],
)
def test_auth_verifier_rejects_wrong_client_or_missing_scope(monkeypatch, client, scope):
    monkeypatch.setattr("auth0_bridge.auth.jwt.get_unverified_header", _fake_header)
    monkeypatch.setattr(
        "auth0_bridge.auth.jwt.decode",
        lambda *a, **k: {
            "iss": "https://tenant.eu.auth0.com/",
            "aud": "https://vandal-auth0-bridge",
            "exp": 2_000_000_000,
            "iat": 1_900_000_000,
            "sub": "auth0|operator",
            "azp": client,
            "scope": scope,
        },
    )
    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://vandal-auth0-bridge",
        allowed_client_ids={"chatgpt-oauth-client"},
        jwks_client=FakeJWKS(),
    )
    assert asyncio.run(verifier.verify_token("signed.jwt.token")) is None


@pytest.mark.parametrize(
    "header",
    [
        {"alg": "HS256", "typ": "at+jwt", "kid": "test-key"},
        {"alg": "RS256", "typ": "JWT", "kid": "test-key"},
        {"alg": "RS256", "typ": "at+jwt"},
        {"alg": "RS256", "typ": "at+jwt", "kid": "test-key", "jku": "https://attacker.invalid/jwks"},
        {"alg": "RS256", "typ": "at+jwt", "kid": "test-key", "crit": ["exp"]},
    ],
)
def test_auth_verifier_rejects_unsafe_or_non_access_token_headers(monkeypatch, header):
    monkeypatch.setattr("auth0_bridge.auth.jwt.get_unverified_header", lambda _token: header)
    decode_called = False

    def unexpected_decode(*args, **kwargs):
        nonlocal decode_called
        decode_called = True
        raise AssertionError("JWT decode must not run for rejected headers.")

    monkeypatch.setattr("auth0_bridge.auth.jwt.decode", unexpected_decode)
    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://vandal-auth0-bridge",
        allowed_client_ids={"chatgpt-oauth-client"},
        jwks_client=FakeJWKS(),
    )
    assert asyncio.run(verifier.verify_token("signed.jwt.token")) is None
    assert decode_called is False


def test_auth_verifier_rejects_conflicting_client_claims(monkeypatch):
    monkeypatch.setattr("auth0_bridge.auth.jwt.get_unverified_header", _fake_header)
    monkeypatch.setattr(
        "auth0_bridge.auth.jwt.decode",
        lambda *a, **k: {
            "iss": "https://tenant.eu.auth0.com/",
            "aud": "https://vandal-auth0-bridge",
            "exp": 2_000_000_000,
            "iat": 1_900_000_000,
            "sub": "auth0|operator",
            "azp": "chatgpt-oauth-client",
            "client_id": "different-client",
            "scope": "auth0:read",
        },
    )
    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://vandal-auth0-bridge",
        allowed_client_ids={"chatgpt-oauth-client"},
        jwks_client=FakeJWKS(),
    )
    assert asyncio.run(verifier.verify_token("signed.jwt.token")) is None


def test_auth_verifier_requires_allowlisted_client_ids():
    with pytest.raises(ValueError):
        Auth0JWTVerifier(
            issuer="https://tenant.eu.auth0.com/",
            audience="https://vandal-auth0-bridge",
            allowed_client_ids=set(),
            jwks_client=FakeJWKS(),
        )


def test_verifier_checks_real_rs256_signature_issuer_audience_and_expiry():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    class RealJWKS:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    verifier = Auth0JWTVerifier(
        issuer="https://tenant.eu.auth0.com/",
        audience="https://bridge.example.com/mcp",
        allowed_client_ids={"chatgpt-client-id"},
        jwks_client=RealJWKS(),
    )
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "https://tenant.eu.auth0.com/",
        "aud": "https://bridge.example.com/mcp",
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "iat": int(now.timestamp()),
        "sub": "auth0|operator",
        "azp": "chatgpt-client-id",
        "scope": "auth0:read",
    }

    valid = jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key", "typ": "at+jwt"},
    )
    assert asyncio.run(verifier.verify_token(valid)) is not None

    wrong_audience = jwt.encode(
        {**claims, "aud": "https://wrong.example"},
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key", "typ": "at+jwt"},
    )
    assert asyncio.run(verifier.verify_token(wrong_audience)) is None

    expired = jwt.encode(
        {**claims, "exp": int((now - timedelta(minutes=1)).timestamp())},
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key", "typ": "at+jwt"},
    )
    assert asyncio.run(verifier.verify_token(expired)) is None

    tampered = valid[:-1] + ("a" if valid[-1] != "a" else "b")
    assert asyncio.run(verifier.verify_token(tampered)) is None
