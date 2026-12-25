from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import ConversationMessage, ConversationThread, User
from app.db.session import get_db
from app.schemas.conversation import (
    ConversationMessageItem,
    ConversationThreadDetail,
    ConversationThreadSummary,
)
from app.security.authorization import get_current_user, require_company_permission

router = APIRouter()


@router.get(
    "/api/companies/{company_id}/conversations",
    response_model=list[ConversationThreadSummary],
)
def list_company_conversations(
    company_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="conversation:read"
    )
    now = datetime.now(timezone.utc)
    last_message = func.max(ConversationMessage.created_at).label("last_message_at")
    statement = (
        select(
            ConversationThread,
            func.count(ConversationMessage.id).label("message_count"),
            last_message,
        )
        .outerjoin(
            ConversationMessage,
            (ConversationMessage.thread_id == ConversationThread.id)
            & (ConversationMessage.company_id == ConversationThread.company_id),
        )
        .where(
            ConversationThread.company_id == company.id,
            ConversationThread.expires_at > now,
            *(
                [ConversationThread.created_by_user_id == current_user.id]
                if membership.role == "employee" else []
            ),
        )
        .group_by(ConversationThread.id)
        .order_by(func.coalesce(last_message, ConversationThread.created_at).desc())
        .limit(limit)
        .offset(offset)
    )
    try:
        rows = db.execute(statement).all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Conversation history is temporarily unavailable.") from None
    return [
        ConversationThreadSummary(
            conversation_id=str(thread.id),
            title=thread.title,
            created_at=thread.created_at,
            expires_at=thread.expires_at,
            message_count=int(count),
            last_message_at=last_message_at,
        )
        for thread, count, last_message_at in rows
    ]


@router.get(
    "/api/companies/{company_id}/conversations/{conversation_id}",
    response_model=ConversationThreadDetail,
)
def read_company_conversation(
    company_id: UUID,
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="conversation:read"
    )
    now = datetime.now(timezone.utc)
    try:
        thread = db.scalar(
            select(ConversationThread).where(
                ConversationThread.id == conversation_id,
                ConversationThread.company_id == company.id,
                ConversationThread.expires_at > now,
                *(
                    [ConversationThread.created_by_user_id == current_user.id]
                    if membership.role == "employee" else []
                ),
            )
        )
        if thread is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        messages = db.scalars(
            select(ConversationMessage)
            .where(
                ConversationMessage.thread_id == thread.id,
                ConversationMessage.company_id == company.id,
            )
            .order_by(ConversationMessage.sequence_number)
        ).all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Conversation history is temporarily unavailable.") from None
    return ConversationThreadDetail(
        conversation_id=str(thread.id),
        title=thread.title,
        created_at=thread.created_at,
        expires_at=thread.expires_at,
        messages=[
            ConversationMessageItem(
                message_id=str(message.id),
                sender_type=message.sender_type,
                content=message.content,
                created_at=message.created_at,
                metadata=message.metadata_json or {},
            )
            for message in messages
        ],
    )
