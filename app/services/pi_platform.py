"""Minimal server-side verification client for Pi Platform user identity."""
from __future__ import annotations

import httpx
from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError


PI_ME_URL = "https://api.minepi.com/v2/me"
MAX_PI_ACCESS_TOKEN_LENGTH = 8192


class PiVerifiedUser(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    uid: str = Field(min_length=1, max_length=255)
    username: str | None = Field(default=None, max_length=100)


async def verify_pi_access_token(access_token: str) -> PiVerifiedUser:
    """Verify a Pi SDK access token with Pi's fixed /me endpoint.

    The token is only forwarded to the fixed HTTPS Pi API endpoint. It is not
    logged, persisted, reflected, or used to authorize a VANDAL company.
    """
    if not isinstance(access_token, str) or not access_token or len(access_token) > MAX_PI_ACCESS_TOKEN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Pi access token.",
            headers={"Cache-Control": "no-store"},
        )

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0), trust_env=False) as client:
            response = await client.get(
                PI_ME_URL,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pi identity provider timed out. Please retry.",
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        ) from None
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pi identity provider is temporarily unavailable.",
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        ) from None

    if response.status_code == 401:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Pi access token was rejected.",
            headers={"Cache-Control": "no-store"},
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pi identity verification is temporarily unavailable.",
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        )

    try:
        payload = response.json()
        verified_user = PiVerifiedUser.model_validate(payload)
    except (ValueError, ValidationError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Pi identity provider returned an invalid response.",
            headers={"Cache-Control": "no-store"},
        ) from None

    return verified_user
