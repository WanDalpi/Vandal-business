"""Short-lived first-party sessions for verified Pi identities."""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
from fastapi import HTTPException, status


PI_SESSION_ISSUER = "https://vandal-business.com/identity/pi"
PI_SESSION_AUDIENCE = "https://api.vandal-business.com"
PI_SESSION_TTL = timedelta(minutes=10)
_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_MIN_RSA_KEY_SIZE = 2048


def _key_material() -> tuple[str, str, str]:
    private_key = os.getenv("PI_SESSION_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    public_key = os.getenv("PI_SESSION_PUBLIC_KEY", "").replace("\\n", "\n").strip()
    key_id = os.getenv("PI_SESSION_KEY_ID", "pi-session-v1").strip()
    if not private_key or not public_key or not _KEY_ID_PATTERN.fullmatch(key_id):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pi sign-in is not configured.",
            headers={"Cache-Control": "no-store"},
        )
    try:
        private_obj = serialization.load_pem_private_key(private_key.encode("utf-8"), password=None)
        public_obj = serialization.load_pem_public_key(public_key.encode("utf-8"))
        if (
            not isinstance(private_obj, RSAPrivateKey)
            or not isinstance(public_obj, RSAPublicKey)
            or private_obj.key_size < _MIN_RSA_KEY_SIZE
            or public_obj.key_size < _MIN_RSA_KEY_SIZE
        ):
            raise ValueError("RSA keys of at least 2048 bits are required")
        # Ensure the configured public key is the matching verifier for the signer.
        derived_public = private_obj.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        configured_public = public_obj.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        if derived_public != configured_public:
            raise ValueError("Signing and verification keys do not match")
    except (TypeError, ValueError, UnsupportedAlgorithm):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pi sign-in key configuration is invalid.",
            headers={"Cache-Control": "no-store"},
        ) from None
    return private_key, public_key, key_id


def validate_pi_session_verifier_configuration() -> tuple[str, str]:
    _private, public_key, key_id = _key_material()
    return public_key, key_id


def create_pi_session_token(user_id: str, pi_uid: str) -> tuple[str, int]:
    private_key, _public_key, key_id = _key_material()
    now = datetime.now(timezone.utc)
    claims = {
        "iss": PI_SESSION_ISSUER,
        "aud": PI_SESSION_AUDIENCE,
        "sub": pi_uid,
        "uid": user_id,
        "token_use": "pi_session",
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + PI_SESSION_TTL).timestamp()),
        "jti": str(uuid4()),
    }
    token = jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": key_id, "typ": "JWT"},
    )
    return token, int(PI_SESSION_TTL.total_seconds())
