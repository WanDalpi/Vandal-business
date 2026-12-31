import os
from functools import lru_cache
from urllib.parse import urlparse

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError, PyJWTError

from app.security.token_revocation import TokenRevocationUnavailable, is_token_revoked
from app.security.pi_session import PI_SESSION_ISSUER, validate_pi_session_verifier_configuration

bearer_scheme = HTTPBearer(auto_error=False)
_ALLOWED_ALGORITHMS = ["RS256"]
_REQUIRED_CLAIMS = ["exp", "iss", "aud", "sub", "iat", "jti"]
_MAX_TOKEN_LENGTH = 16_384
_FORBIDDEN_JWT_HEADERS = {"jku", "jwk", "x5u", "crit"}


@lru_cache(maxsize=4)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(
        jwks_url,
        cache_keys=False,
        cache_jwk_set=True,
        lifespan=300,
        timeout=5,
    )


def _oidc_settings() -> tuple[str, str, str, set[str]]:
    issuer = os.getenv("OIDC_ISSUER", "").strip()
    audience = os.getenv("OIDC_AUDIENCE", "").strip()
    jwks_url = os.getenv("OIDC_JWKS_URL", "").strip()
    allowed_client_ids = {
        item.strip()
        for item in os.getenv("OIDC_ALLOWED_CLIENT_IDS", "").split(",")
        if item.strip()
    }

    if not issuer or not audience or not jwks_url or not allowed_client_ids or audience in allowed_client_ids:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )

    issuer_parts = urlparse(issuer)
    jwks_parts = urlparse(jwks_url)
    if (
        issuer_parts.scheme != "https"
        or not issuer_parts.netloc
        or issuer_parts.username
        or issuer_parts.password
        or issuer_parts.query
        or issuer_parts.fragment
        or jwks_parts.scheme != "https"
        or not jwks_parts.netloc
        or jwks_parts.username
        or jwks_parts.password
        or jwks_parts.query
        or jwks_parts.fragment
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )

    return issuer, audience, jwks_url, allowed_client_ids


async def _verify_pi_session(token: str) -> dict:
    """Validate a first-party Pi session with a dedicated pinned RSA public key."""
    if not token or len(token) > _MAX_TOKEN_LENGTH:
        raise HTTPException(status_code=401, detail="Invalid access token.", headers={"WWW-Authenticate": "Bearer"})
    try:
        header = jwt.get_unverified_header(token)
        public_key, expected_kid = validate_pi_session_verifier_configuration()
        if (
            header.get("alg") != "RS256"
            or header.get("typ") != "JWT"
            or header.get("kid") != expected_kid
            or _FORBIDDEN_JWT_HEADERS.intersection(header)
        ):
            raise PyJWTError("Unexpected Pi session token header.")
        claims = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            issuer=PI_SESSION_ISSUER,
            audience="https://api.vandal-business.com",
            leeway=5,
            options={"require": ["exp", "iss", "aud", "sub", "iat", "nbf", "jti", "uid", "token_use"]},
        )
        if (
            claims.get("token_use") != "pi_session"
            or not isinstance(claims.get("sub"), str)
            or not claims["sub"].strip()
            or not isinstance(claims.get("uid"), str)
            or not claims["uid"].strip()
            or not isinstance(claims.get("jti"), str)
            or not claims["jti"].strip()
        ):
            raise PyJWTError("Invalid Pi session claims.")
    except HTTPException:
        raise
    except (PyJWKClientError, PyJWTError, ValueError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    try:
        if await is_token_revoked(claims):
            raise HTTPException(
                status_code=401,
                detail="Access token has been revoked.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except TokenRevocationUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Token authorization is temporarily unavailable.",
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        ) from None
    return claims


async def require_authenticated_operator(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    if not token or len(token) > _MAX_TOKEN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        unverified_claims = jwt.decode(token, options={"verify_signature": False, "verify_exp": False})
    except (PyJWTError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid access token.", headers={"WWW-Authenticate": "Bearer"}) from None
    if unverified_claims.get("iss") == PI_SESSION_ISSUER:
        return await _verify_pi_session(token)

    issuer, audience, jwks_url, allowed_client_ids = _oidc_settings()
    if not token or len(token) > _MAX_TOKEN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        header = jwt.get_unverified_header(token)
        token_type = header.get("typ", "")
        if not isinstance(token_type, str) or token_type.lower() not in {"at+jwt", "application/at+jwt"}:
            raise PyJWTError("Unexpected token profile.")
        if header.get("alg") != "RS256":
            raise PyJWTError("Unsupported signing algorithm.")
        key_id = header.get("kid")
        if not isinstance(key_id, str) or not key_id.strip() or len(key_id) > 256:
            raise PyJWTError("Invalid signing key identifier.")
        if _FORBIDDEN_JWT_HEADERS.intersection(header):
            raise PyJWTError("Unsupported or externally referenced JWT header.")
        signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=_ALLOWED_ALGORITHMS,
            issuer=issuer,
            audience=audience,
            leeway=30,
            options={"require": _REQUIRED_CLAIMS + ["client_id"]},
        )
        client_id = claims.get("client_id")
        token_id = claims.get("jti")
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise PyJWTError("Invalid subject identifier.")
        if not isinstance(client_id, str) or client_id not in allowed_client_ids:
            raise PyJWTError("Unapproved OAuth client.")
        if not isinstance(token_id, str) or not token_id.strip():
            raise PyJWTError("Invalid access-token identifier.")
    except PyJWKClientConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity provider is temporarily unavailable.",
        ) from None
    except (PyJWKClientError, PyJWTError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    try:
        if await is_token_revoked(claims):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Access token has been revoked.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except TokenRevocationUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token authorization is temporarily unavailable.",
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        ) from None

    return claims
