import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


InviteRole = Literal["admin", "employee"]


class InvitationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=6, max_length=320)
    role: InviteRole = "employee"

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("A valid email address is required.")
        return normalized


class InvitationAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=128, pattern=r"^\\S+$")


class InvitationCreatedResponse(BaseModel):
    invitation_id: UUID
    email: str
    role: InviteRole
    invitation_token: str
    expires_at: str


class InvitationListItem(BaseModel):
    invitation_id: UUID
    email: str
    role: InviteRole
    created_at: str
    expires_at: str
    accepted_at: str | None
    revoked_at: str | None
    status: Literal["pending", "accepted", "revoked", "expired"]


class InvitationAcceptedResponse(BaseModel):
    company_id: UUID
    role: InviteRole
    active: bool
