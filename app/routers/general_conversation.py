"""Authenticated, tool-free general conversation API, separate from connected apps."""
from __future__ import annotations

import logging
import os
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.conversation import (
    ConversationGenerationError,
    ConversationRouteRequired,
    generate_general_reply,
)
from app.db.models import User
from app.db.session import get_db
from app.security.authorization import get_current_user, require_company_permission


logger = logging.getLogger(__name__)
router = APIRouter(tags=["general-conversation"])


def _log_conversation_failure(stage: str, exc: Exception) -> None:
    """Log safe failure metadata only; never log exception messages or request content."""
    root_cause = exc
    for _ in range(4):
        cause = root_cause.__cause__
        if not isinstance(cause, BaseException):
            break
        root_cause = cause

    logger.warning(
        "General conversation failed during %s "
        "(exception=%s, status=%s, code=%s, request_id=%s)",
        stage,
        type(root_cause).__name__,
        getattr(root_cause, "status_code", None),
        getattr(root_cause, "code", None),
        getattr(root_cause, "request_id", None),
    )


class ConversationContextItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class GeneralConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    context: list[ConversationContextItem] = Field(default_factory=list, max_length=8)


class GeneralConversationResponse(BaseModel):
    answer: str


@router.post(
    "/api/companies/{company_id}/agent/conversation",
    response_model=GeneralConversationResponse,
)
def general_conversation(
    company_id: UUID,
    payload: GeneralConversationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Answer ordinary conversation only; capability requests are routed elsewhere."""
    require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="conversation:write",
    )

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="AI provider is not configured.")

    # Release the authenticated DB transaction before making the external model call.
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="VANDAL could not safely start the conversation.",
        ) from None

    try:
        answer = generate_general_reply(
            client=OpenAI(api_key=api_key),
            user_message=payload.message,
            conversation_context=[item.model_dump() for item in payload.context],
            model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        )
    except ConversationRouteRequired as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "capability_required",
                "intent": exc.analysis.intent,
                "message": "This request belongs in a dedicated business capability.",
            },
        ) from None
    except ConversationGenerationError as exc:
        _log_conversation_failure("conversation_generation", exc)
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely generate a conversational response.",
        ) from None
    except Exception as exc:
        _log_conversation_failure("conversation_request", exc)
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely generate a conversational response.",
        ) from None

    return GeneralConversationResponse(answer=answer)
