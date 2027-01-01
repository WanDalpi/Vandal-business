from __future__ import annotations

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app.security.pi_session import (
    PI_SESSION_AUDIENCE,
    PI_SESSION_ISSUER,
    create_pi_session_token,
    validate_pi_session_verifier_configuration,
)


def _configure_keys(monkeypatch, *, matching: bool = True, key_size: int = 2048) -> tuple[str, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=key_size)
    public = private.public_key()
    if not matching:
        public = rsa.generate_private_key(public_exponent=65537, key_size=key_size).public_key()
    private_pem = private.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    public_pem = public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    monkeypatch.setenv("PI_SESSION_PRIVATE_KEY", private_pem)
    monkeypatch.setenv("PI_SESSION_PUBLIC_KEY", public_pem)
    monkeypatch.setenv("PI_SESSION_KEY_ID", "test-pi-key")
    return private_pem, public_pem


def test_pi_session_token_is_short_lived_and_scoped(monkeypatch):
    _private_pem, public_pem = _configure_keys(monkeypatch)
    token, expires_in = create_pi_session_token("user-123", "pi-uid-456")
    claims = jwt.decode(
        token,
        public_pem,
        algorithms=["RS256"],
        issuer=PI_SESSION_ISSUER,
        audience=PI_SESSION_AUDIENCE,
    )
    assert expires_in == 600
    assert claims["sub"] == "pi-uid-456"
    assert claims["uid"] == "user-123"
    assert claims["token_use"] == "pi_session"
    assert claims["exp"] - claims["iat"] == 600
    assert jwt.get_unverified_header(token)["kid"] == "test-pi-key"


def test_pi_session_signing_and_verification_keys_must_match(monkeypatch):
    _configure_keys(monkeypatch, matching=False)
    with pytest.raises(HTTPException) as exc:
        validate_pi_session_verifier_configuration()
    assert exc.value.status_code == 503


def test_pi_session_requires_both_rsa_keys(monkeypatch):
    monkeypatch.delenv("PI_SESSION_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("PI_SESSION_PUBLIC_KEY", raising=False)
    with pytest.raises(HTTPException) as exc:
        validate_pi_session_verifier_configuration()
    assert exc.value.status_code == 503


def test_pi_session_rejects_weak_rsa_keys(monkeypatch):
    _configure_keys(monkeypatch, key_size=1024)
    with pytest.raises(HTTPException) as exc:
        validate_pi_session_verifier_configuration()
    assert exc.value.status_code == 503
    assert "invalid" in exc.value.detail.lower()


@pytest.mark.parametrize("key_id", ["bad key", "key/with/slash", "line\nbreak", "x" * 129])
def test_pi_session_rejects_unsafe_key_identifiers(monkeypatch, key_id):
    _configure_keys(monkeypatch)
    monkeypatch.setenv("PI_SESSION_KEY_ID", key_id)
    with pytest.raises(HTTPException) as exc:
        validate_pi_session_verifier_configuration()
    assert exc.value.status_code == 503


def test_pi_session_rejects_malformed_pem_without_leaking_details(monkeypatch):
    monkeypatch.setenv("PI_SESSION_PRIVATE_KEY", "not a PEM private key")
    monkeypatch.setenv("PI_SESSION_PUBLIC_KEY", "not a PEM public key")
    monkeypatch.setenv("PI_SESSION_KEY_ID", "test-pi-key")
    with pytest.raises(HTTPException) as exc:
        validate_pi_session_verifier_configuration()
    assert exc.value.status_code == 503
    assert "PEM" not in exc.value.detail


def test_pi_session_verifier_checks_signature_kid_and_revocation(monkeypatch):
    import asyncio

    from fastapi import HTTPException
    from app.security.oidc import _verify_pi_session

    private_pem, _public_pem = _configure_keys(monkeypatch)

    async def verify_not_revoked():
        return False

    async def revoked():
        return True

    async def run_with_revocation(value):
        monkeypatch.setattr("app.security.oidc.is_token_revoked", lambda _claims: value())
        return await _verify_pi_session(token)

    monkeypatch.setattr("app.security.oidc.is_token_revoked", lambda _claims: verify_not_revoked())
    token, _ = create_pi_session_token("user-verified", "pi-user-verified")
    claims = asyncio.run(_verify_pi_session(token))
    assert claims["uid"] == "user-verified"
    assert claims["token_use"] == "pi_session"

    with pytest.raises(HTTPException) as exc:
        asyncio.run(run_with_revocation(revoked))
    assert exc.value.status_code == 401

    header = jwt.get_unverified_header(token)
    header["kid"] = "attacker-key"
    tampered_header = jwt.encode(
        jwt.decode(token, options={"verify_signature": False, "verify_exp": False}),
        private_pem,
        algorithm="RS256",
        headers=header,
    )
    with pytest.raises(HTTPException) as exc:
        asyncio.run(_verify_pi_session(tampered_header))
    assert exc.value.status_code == 401


async def _not_revoked():
    return False
