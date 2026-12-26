from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ConversationThreadSummary(BaseModel):
    conversation_id: str
    title: str
    created_at: datetime
    expires_at: datetime
    message_count: int
    last_message_at: datetime | None = None


class ConversationMessageItem(BaseModel):
    message_id: str
    sender_type: str
    content: str
    created_at: datetime
    metadata: dict[str, Any]


class ConversationThreadDetail(BaseModel):
    conversation_id: str
    title: str
    created_at: datetime
    expires_at: datetime
    messages: list[ConversationMessageItem]
