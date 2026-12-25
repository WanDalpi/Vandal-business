from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


MemoryCategory = Literal["service", "pricing", "hours", "policy", "contact", "operations", "other"]
ReviewStatus = Literal["approved", "rejected"]


class ConversationSummaryResponse(BaseModel):
    summary_id: str
    conversation_id: str
    summary_text: str
    source_message_ids: list[str]
    source_through_sequence: int
    status: str
    created_at: datetime
    expires_at: datetime


class BusinessMemoryFactCreate(BaseModel):
    fact_text: str = Field(min_length=1, max_length=2000)
    category: MemoryCategory
    scope: str = Field(default="company", min_length=1, max_length=120)
    source_conversation_id: UUID | None = None
    source_message_ids: list[UUID] = Field(default_factory=list, max_length=20)
    confidence: float = Field(default=0.8, ge=0, le=1)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    supersedes_fact_id: UUID | None = None

    @field_validator("fact_text", "scope")
    @classmethod
    def trim_required_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Text fields cannot be blank.")
        return value

    @field_validator("valid_from", "valid_until")
    @classmethod
    def require_timezone_aware_dates(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Memory fact dates must include a timezone.")
        return value


class BusinessMemoryFactReview(BaseModel):
    status: ReviewStatus


class BusinessMemoryFactResponse(BaseModel):
    fact_id: str
    fact_text: str
    category: str
    scope: str
    status: str
    source_type: str
    source_conversation_id: str | None
    source_message_ids: list[str]
    confidence: float
    created_by_user_id: str
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None
    supersedes_fact_id: str | None
    valid_from: datetime
    valid_until: datetime | None
    created_at: datetime
    expires_at: datetime


class ConversationDeletionResponse(BaseModel):
    conversation_id: str
    deleted: bool
    messages_deleted: int
    summaries_deleted: int
    facts_deleted: int


class ConversationPurgeRequest(BaseModel):
    batch_size: int = Field(default=100, ge=1, le=500)


class ConversationPurgeResponse(BaseModel):
    threads_deleted: int
    messages_deleted: int
    summaries_deleted: int
    facts_deleted: int
    has_more: bool


class ConversationDeletionResponse(BaseModel):
    conversation_id: str
    deleted: bool
    messages_deleted: int
    summaries_deleted: int
    facts_deleted: int


class ConversationPurgeRequest(BaseModel):
    batch_size: int = Field(default=100, ge=1, le=500)


class ConversationPurgeResponse(BaseModel):
    threads_deleted: int
    messages_deleted: int
    summaries_deleted: int
    facts_deleted: int
    has_more: bool
