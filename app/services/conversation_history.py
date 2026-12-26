"""Small, explicit retention policy for persisted conversation history."""
import os

DEFAULT_CONVERSATION_RETENTION_DAYS = 30
MIN_CONVERSATION_RETENTION_DAYS = 1
MAX_CONVERSATION_RETENTION_DAYS = 365


def conversation_retention_days() -> int:
    raw = os.getenv("CONVERSATION_RETENTION_DAYS", str(DEFAULT_CONVERSATION_RETENTION_DAYS)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("CONVERSATION_RETENTION_DAYS must be an integer.") from exc
    if not MIN_CONVERSATION_RETENTION_DAYS <= value <= MAX_CONVERSATION_RETENTION_DAYS:
        raise ValueError("CONVERSATION_RETENTION_DAYS must be between 1 and 365.")
    return value
