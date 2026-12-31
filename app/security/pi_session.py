"""Short-lived first-party sessions for verified Pi identities."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from fastapi import HTTPException, status


PI_SESSION_ISSUER = "https://vandal-business.com/identity/pi"
PI_SESSION_AUDIENCE = "https://api.vandal-business.com"
PI_SESSION_TTL = timedelta(minutes=10)


def _key_material() -> tuple[str, str, str]:
    private_key = os.getenv("PI_SESSION_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    public_key = os.getenv("PI_SESSION_PUBLIC_KEY", "").replace("\\n", "\n").strip()
    key_id = os.getenv("PI_SESSION_KEY_ID", "pi-session-v1").strip()
    if not private_key or not public_key or not key_id or len(key_id) > 128:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pi sign-in is not configured.",
            headers={"Cache-Control": "no-store"},
        )
    try:
        # Validate both configured keys before provisioning an account.
        jwt.algorithms.RSAAlgorithm.from_jwk(
            jwt.algorithms.RSAAlgorithm.to_jwk(
                jwt.algorithms.RSAAlgorithm.from_jwk(
                    jwt.algorithms.RSAAlgorithm.to_jwk(
                        __import__("cryptography").hazmat.primitives.serialization.load_pem_public_key(
                            public_key.encode("utf-8")
                        )
                    )
                )
            )
        )
        jwt.algorithms.RSAAlgorithm.from_jwk(
            jwt.algorithms.RSAAlgorithm.to_jwk(
                __import__("cryptography").hazmat.primitives.serialization.load_pem_private_key(
                    private_key.encode("utf-8"), password=None
                )
            )
        )
    except Exception:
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
    expires_at = now + PI_SESSION_TTL
    claims = {
        "iss": PI_SESSION_ISSUER,
        "aud": PI_SESSION_AUDIENCE,
        "sub": pi_uid,
        "uid": user_id,
        "token_use": "pi_session",
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid4()),
    }
    token = jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": key_id, "typ": "JWT"},
    )
    return token, int(PI_SESSION_TTL.total_seconds())
