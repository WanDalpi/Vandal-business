from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator


MemberRole = Literal["owner", "admin", "employee"]


class MemberCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    role: MemberRole = "employee"


class MemberUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MemberRole | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def require_at_least_one_change(self):
        if self.role is None and self.active is None:
            raise ValueError("At least one membership field must be provided.")
        return self


class MemberResponse(BaseModel):
    user_id: UUID
    role: MemberRole
    active: bool
