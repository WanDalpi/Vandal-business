"""Validate ChatGPT-to-bridge Auth0 access tokens (resource-server side)."""
from __future__ import annotations

from typing import Any

import jwt
from mcp.server.auth.provider import AccessToken, TokenVerifier


_FORBIDDEN_JWT_HEADERS = {"jku", "jwk", "x5u", "crit"}
_REQUIRED_RFC9068_CLAIMS = [
    "exp",
    "iat",
    "iss",
    "aud",
    "sub",
    "jti",
    "client_id",
]


class Auth0JWTVerifier(TokenVerifier):
    """Fail-closed RFC 9068 RS256 verifier for one Auth0 issuer and API."""

    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        allowed_client_ids: set[str],
        jwks_client: Any | None = None,
    ) -> None:
        if not issuer.startswith("https://") or not audience:
            raise ValueError("Auth0 bridge issuer and audience must be configured.")
        if not allowed_client_ids or any(not item for item in allowed_client_ids):
            raise ValueError("At least one allowed OAuth client ID is required.")
        self.issuer = issuer.rstrip("/") + "/"
        self.audience = audience
        self.allowed_client_ids = frozenset(allowed_client_ids)
        self._jwks = jwks_client or jwt.PyJWKClient(
            f"{self.issuer}.well-known/jwks.json",
            cache_jwk_set=True,
            lifespan=300,
            timeout=5,
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        if not isinstance(token, str) or not token or len(token) > 16384:
            return None
        try:
            header = jwt.get_unverified_header(token)
            token_type = header.get("typ", "")
            if (
                not isinstance(token_type, str)
                or token_type.lower() not in {"at+jwt", "application/at+jwt"}
                or header.get("alg") != "RS256"
                or not isinstance(header.get("kid"), str)
                or not header["kid"].strip()
                or len(header["kid"]) > 256
                or _FORBIDDEN_JWT_HEADERS.intersection(header)
            ):
                return None

            signing_key = self._jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                leeway=30,
                options={"require": _REQUIRED_RFC9068_CLAIMS},
            )

            client_id = claims.get("client_id")
            token_id = claims.get("jti")
            subject = claims.get("sub")
            if (
                not isinstance(client_id, str)
                or not client_id
                or client_id not in self.allowed_client_ids
                or not isinstance(token_id, str)
                or not token_id.strip()
                or not isinstance(subject, str)
                or not subject
            ):
                return None

            # Auth0 may also emit azp. If present, it must agree with RFC 9068 client_id.
            azp = claims.get("azp")
            if azp is not None and azp != client_id:
                return None

            raw_scope = claims.get("scope", "")
            if not isinstance(raw_scope, str):
                return None
            scopes = raw_scope.split()
            if "auth0:read" not in scopes:
                return None

            return AccessToken(
                token=token,
                client_id=client_id,
                scopes=scopes,
                expires_at=int(claims["exp"]),
                resource=self.audience,
                subject=subject,
                claims=claims,
            )
        except Exception:
            return None
