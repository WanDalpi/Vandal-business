"""Validate ChatGPT-to-bridge Auth0 access tokens (resource-server side)."""
from __future__ import annotations
from typing import Any
import jwt
from mcp.server.auth.provider import AccessToken, TokenVerifier


class Auth0JWTVerifier(TokenVerifier):
    """Fail-closed RS256 verifier for one Auth0 issuer, API audience and client set."""
    def __init__(self, *, issuer: str, audience: str, allowed_client_ids: set[str], jwks_client: Any | None = None) -> None:
        if not issuer.startswith("https://") or not audience:
            raise ValueError("Auth0 bridge issuer and audience must be configured.")
        if not allowed_client_ids or any(not item for item in allowed_client_ids):
            raise ValueError("At least one allowed OAuth client ID is required.")
        self.issuer = issuer.rstrip("/") + "/"
        self.audience = audience
        self.allowed_client_ids = frozenset(allowed_client_ids)
        self._jwks = jwks_client or jwt.PyJWKClient(
            f"{self.issuer}.well-known/jwks.json", cache_jwk_set=True, lifespan=300, timeout=5
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        if not isinstance(token, str) or not token or len(token) > 16384:
            return None
        try:
            signing_key = self._jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, signing_key.key, algorithms=["RS256"], audience=self.audience,
                issuer=self.issuer, leeway=30,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
            client_id = claims.get("azp") or claims.get("client_id")
            if client_id not in self.allowed_client_ids:
                return None
            raw_scope = claims.get("scope", "")
            scopes = raw_scope.split() if isinstance(raw_scope, str) else []
            if "auth0:read" not in scopes:
                return None
            subject = claims.get("sub")
            if not isinstance(subject, str) or not subject:
                return None
            return AccessToken(
                token=token, client_id=client_id, scopes=scopes,
                expires_at=int(claims["exp"]), resource=self.audience,
                subject=subject, claims=claims,
            )
        except Exception:
            return None
