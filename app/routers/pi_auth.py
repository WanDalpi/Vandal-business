"""Pi authentication verification; intentionally does not create an app session."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.services.pi_platform import verify_pi_access_token


router = APIRouter(prefix="/api/pi/auth", tags=["pi-auth"])


class PiVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accessToken: SecretStr = Field(min_length=1, max_length=8192)


class PiVerifyResponse(BaseModel):
    verified: bool = True
    uid: str
    username: str | None = None
    workspace_access: bool = False
    next_step: str = "account_linking_required"


@router.post("/verify", response_model=PiVerifyResponse)
async def verify_pi_identity(payload: PiVerifyRequest) -> PiVerifyResponse:
    """Verify the SDK token with Pi; no user or company privileges are granted."""
    user = await verify_pi_access_token(payload.accessToken.get_secret_value())
    return PiVerifyResponse(uid=user.uid, username=user.username)
