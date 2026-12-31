from __future__ import annotations

from datetime import datetime, timezone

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


def _configure_keys(monkeypatch, *, matching: bool = True) -> tuple[str, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key()
    if not matching:
        public = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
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
    private_pem, public_pem = _configure_keys(monkeypatch)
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
