"""Authenticated, tool-free general conversation API, separate from connected apps."""
from __future__ import annotations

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


router = APIRouter(tags=["general-conversation"])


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
    except ConversationGenerationError:
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely generate a conversational response.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely generate a conversational response.",
        ) from None

    return GeneralConversationResponse(answer=answer)
