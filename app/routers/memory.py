from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import (
    AuditEvent,
    BusinessMemoryFact,
    ConversationMessage,
    ConversationSummary,
    ConversationThread,
    User,
)
from app.db.session import get_db
from app.schemas.memory import (
    BusinessMemoryFactCreate,
    BusinessMemoryFactResponse,
    BusinessMemoryFactReview,
    ConversationSummaryResponse,
    ConversationDeletionResponse,
    ConversationPurgeRequest,
    ConversationPurgeResponse,
)
from app.security.authorization import (
    get_current_user,
    require_company_permission,
    restore_authenticated_user_context,
)
from app.services.memory import (
    MemoryProviderError,
    MemoryProviderNotConfigured,
    create_conversation_summary,
)

router = APIRouter()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _summary_response(summary: ConversationSummary) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        summary_id=str(summary.id),
        conversation_id=str(summary.conversation_id),
        summary_text=summary.summary_text,
        source_message_ids=[str(value) for value in (summary.source_message_ids or [])],
        source_through_sequence=summary.source_through_sequence,
        status=summary.status,
        created_at=summary.created_at,
        expires_at=summary.expires_at,
    )


def _fact_response(fact: BusinessMemoryFact) -> BusinessMemoryFactResponse:
    return BusinessMemoryFactResponse(
        fact_id=str(fact.id),
        fact_text=fact.fact_text,
        category=fact.category,
        scope=fact.scope,
        status=fact.status,
        source_type=fact.source_type,
        source_conversation_id=str(fact.source_conversation_id) if fact.source_conversation_id else None,
        source_message_ids=[str(value) for value in (fact.source_message_ids or [])],
        confidence=float(fact.confidence),
        created_by_user_id=str(fact.created_by_user_id),
        reviewed_by_user_id=str(fact.reviewed_by_user_id) if fact.reviewed_by_user_id else None,
        reviewed_at=fact.reviewed_at,
        supersedes_fact_id=str(fact.supersedes_fact_id) if fact.supersedes_fact_id else None,
        valid_from=fact.valid_from,
        valid_until=fact.valid_until,
        created_at=fact.created_at,
        expires_at=fact.expires_at,
    )


def _visible_thread(db: Session, *, company_id: UUID, conversation_id: UUID, user: User, role: str):
    now = datetime.now(timezone.utc)
    filters = [
        ConversationThread.id == conversation_id,
        ConversationThread.company_id == company_id,
        ConversationThread.expires_at > now,
    ]
    if role == "employee":
        filters.append(ConversationThread.created_by_user_id == user.id)
    return db.scalar(select(ConversationThread).where(*filters))


@router.post(
    "/api/companies/{company_id}/conversations/{conversation_id}/summaries/generate",
    response_model=ConversationSummaryResponse,
    status_code=201,
)
def generate_conversation_summary(
    company_id: UUID,
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:propose"
    )
    try:
        thread = _visible_thread(
            db, company_id=company.id, conversation_id=conversation_id,
            user=current_user, role=membership.role,
        )
        if thread is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        messages = db.scalars(
            select(ConversationMessage)
            .where(
                ConversationMessage.thread_id == thread.id,
                ConversationMessage.company_id == company.id,
            )
            .order_by(ConversationMessage.sequence_number.desc())
            .limit(20)
        ).all()
        messages = list(reversed(messages))
        if not messages:
            raise HTTPException(status_code=422, detail="Conversation has no messages to summarize.")
        remaining = 12000
        selected_messages = []
        for message in reversed(messages):
            if remaining <= 0:
                break
            content = message.content[:remaining]
            selected_messages.append((message, content))
            remaining -= len(content)
        selected_messages.reverse()
        summary_input = [
            {
                "sequence": message.sequence_number,
                "sender": message.sender_type,
                "content": content,
            }
            for message, content in selected_messages
        ]
        source_messages = [message for message, _content in selected_messages]
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Conversation is temporarily unavailable.") from None

    try:
        summary_text = create_conversation_summary(summary_input)
    except MemoryProviderNotConfigured:
        raise HTTPException(status_code=503, detail="AI provider is not configured.") from None
    except MemoryProviderError:
        raise HTTPException(status_code=502, detail="Conversation summary could not be generated safely.") from None

    # The earlier commit released the transaction before the model call,
    # so revalidate membership and restore transaction-local RLS context.
    restore_authenticated_user_context(db, current_user)
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:propose"
    )
    now = datetime.now(timezone.utc)
    thread = db.scalar(
        select(ConversationThread).where(
            ConversationThread.id == conversation_id,
            ConversationThread.company_id == company.id,
            ConversationThread.expires_at > now,
        )
    )
    if thread is None:
        raise HTTPException(status_code=409, detail="Conversation expired while the summary was being generated.")
    summary = ConversationSummary(
        id=uuid4(),
        company_id=company.id,
        conversation_id=thread.id,
        summary_text=summary_text,
        source_message_ids=[str(message.id) for message in source_messages],
        source_through_sequence=max(message.sequence_number for message in source_messages),
        status="pending_review",
        created_by_user_id=current_user.id,
        created_at=now,
        expires_at=_as_utc(thread.expires_at),
    )
    db.add(summary)
    db.add(
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="conversation.summary_generated",
            target_type="conversation_summary",
            target_id=str(summary.id),
            details={"source_message_count": len(source_messages), "status": "pending_review"},
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A summary already exists for this conversation version.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Conversation summary could not be saved.") from None
    return _summary_response(summary)


@router.get(
    "/api/companies/{company_id}/conversations/{conversation_id}/summaries",
    response_model=list[ConversationSummaryResponse],
)
def list_conversation_summaries(
    company_id: UUID,
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="conversation:read"
    )
    if _visible_thread(
        db, company_id=company.id, conversation_id=conversation_id,
        user=current_user, role=membership.role,
    ) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    summary_filters = [
        ConversationSummary.company_id == company.id,
        ConversationSummary.conversation_id == conversation_id,
    ]
    if membership.role == "employee":
        summary_filters.append(ConversationSummary.status == "approved")
    summaries = db.scalars(
        select(ConversationSummary)
        .where(*summary_filters)
        .order_by(ConversationSummary.created_at.desc())
    ).all()
    return [_summary_response(item) for item in summaries]


@router.post(
    "/api/companies/{company_id}/conversations/{conversation_id}/summaries/{summary_id}/review",
    response_model=ConversationSummaryResponse,
)
def review_conversation_summary(
    company_id: UUID,
    conversation_id: UUID,
    summary_id: UUID,
    decision: BusinessMemoryFactReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:manage"
    )
    summary = db.scalar(
        select(ConversationSummary).where(
            ConversationSummary.id == summary_id,
            ConversationSummary.company_id == company.id,
            ConversationSummary.conversation_id == conversation_id,
        )
    )
    if summary is None:
        raise HTTPException(status_code=404, detail="Summary not found.")
    if summary.status != "pending_review":
        raise HTTPException(status_code=409, detail="Only pending summaries can be reviewed.")
    now = datetime.now(timezone.utc)
    summary.status = decision.status
    summary.reviewed_by_user_id = current_user.id
    summary.reviewed_at = now
    db.add(
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type=f"conversation.summary_{decision.status}",
            target_type="conversation_summary",
            target_id=str(summary.id),
            details={"status": decision.status},
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Summary review could not be saved.") from None
    return _summary_response(summary)


@router.post(
    "/api/companies/{company_id}/memory/facts",
    response_model=BusinessMemoryFactResponse,
    status_code=201,
)
def propose_business_memory_fact(
    company_id: UUID,
    payload: BusinessMemoryFactCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:propose"
    )
    now = datetime.now(timezone.utc)
    if payload.source_conversation_id is not None:
        if not payload.source_message_ids:
            raise HTTPException(status_code=422, detail="Conversation-sourced facts require message provenance.")
        thread = _visible_thread(
            db, company_id=company.id, conversation_id=payload.source_conversation_id,
            user=current_user, role=membership.role,
        )
        if thread is None:
            raise HTTPException(status_code=404, detail="Source conversation not found.")
        source_ids = list(dict.fromkeys(payload.source_message_ids))
        source_rows = db.scalars(
            select(ConversationMessage).where(
                ConversationMessage.company_id == company.id,
                ConversationMessage.thread_id == thread.id,
                ConversationMessage.id.in_(source_ids),
            )
        ).all()
        if len(source_rows) != len(source_ids):
            raise HTTPException(status_code=422, detail="Every source message must belong to the selected conversation.")
        source_type = "conversation"
        expires_at = _as_utc(thread.expires_at)
    else:
        if payload.source_message_ids:
            raise HTTPException(status_code=422, detail="Source message IDs require a source conversation.")
        source_ids = []
        source_type = "manual"
        expires_at = now + timedelta(days=365)

    effective_valid_from = payload.valid_from or now
    if payload.valid_until is not None and payload.valid_until <= effective_valid_from:
        raise HTTPException(status_code=422, detail="valid_until must be later than valid_from.")
    if payload.supersedes_fact_id is not None:
        old_fact = db.scalar(
            select(BusinessMemoryFact).where(
                BusinessMemoryFact.id == payload.supersedes_fact_id,
                BusinessMemoryFact.company_id == company.id,
                BusinessMemoryFact.status == "approved",
            )
        )
        if old_fact is None:
            raise HTTPException(status_code=404, detail="Approved fact to supersede was not found.")
        expires_at = min(expires_at, _as_utc(old_fact.expires_at))

    if effective_valid_from >= expires_at:
        raise HTTPException(status_code=422, detail="valid_from must be earlier than the memory retention expiry.")

    fact = BusinessMemoryFact(
        id=uuid4(),
        company_id=company.id,
        fact_text=payload.fact_text.strip(),
        category=payload.category,
        scope=payload.scope.strip(),
        status="pending_review",
        source_type=source_type,
        source_conversation_id=payload.source_conversation_id,
        source_message_ids=[str(value) for value in source_ids],
        confidence=payload.confidence,
        created_by_user_id=current_user.id,
        supersedes_fact_id=payload.supersedes_fact_id,
        valid_from=effective_valid_from,
        valid_until=payload.valid_until,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(fact)
    db.add(
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="business_memory_fact.proposed",
            target_type="business_memory_fact",
            target_id=str(fact.id),
            details={
                "category": fact.category,
                "source_type": fact.source_type,
                "source_message_count": len(source_ids),
            },
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Business memory proposal could not be saved.") from None
    return _fact_response(fact)


@router.get(
    "/api/companies/{company_id}/memory/facts",
    response_model=list[BusinessMemoryFactResponse],
)
def list_business_memory_facts(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="conversation:read"
    )
    now = datetime.now(timezone.utc)
    fact_filters = [
        BusinessMemoryFact.company_id == company.id,
            BusinessMemoryFact.expires_at > now,
            BusinessMemoryFact.valid_from <= now,
            (BusinessMemoryFact.valid_until.is_(None) | (BusinessMemoryFact.valid_until > now)),
    ]
    if membership.role == "employee":
        fact_filters.append(BusinessMemoryFact.status == "approved")
    facts = db.scalars(
        select(BusinessMemoryFact)
        .where(*fact_filters)
        .order_by(BusinessMemoryFact.created_at.desc())
        .limit(limit)
    ).all()
    return [_fact_response(item) for item in facts]


@router.post(
    "/api/companies/{company_id}/memory/facts/{fact_id}/review",
    response_model=BusinessMemoryFactResponse,
)
def review_business_memory_fact(
    company_id: UUID,
    fact_id: UUID,
    decision: BusinessMemoryFactReview,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:manage"
    )
    fact = db.scalar(
        select(BusinessMemoryFact).where(
            BusinessMemoryFact.id == fact_id,
            BusinessMemoryFact.company_id == company.id,
        )
    )
    if fact is None:
        raise HTTPException(status_code=404, detail="Business memory fact not found.")
    if fact.status != "pending_review":
        raise HTTPException(status_code=409, detail="Only pending facts can be reviewed.")
    now = datetime.now(timezone.utc)
    old_fact = None
    if decision.status == "approved" and fact.supersedes_fact_id is not None:
        old_fact = db.scalar(
            select(BusinessMemoryFact).where(
                BusinessMemoryFact.id == fact.supersedes_fact_id,
                BusinessMemoryFact.company_id == company.id,
                BusinessMemoryFact.status == "approved",
            )
        )
        if old_fact is None:
            raise HTTPException(status_code=409, detail="Fact to supersede is no longer approved.")
        old_fact.status = "superseded"
        old_fact.reviewed_by_user_id = current_user.id
        old_fact.reviewed_at = now
    fact.status = decision.status
    fact.reviewed_by_user_id = current_user.id
    fact.reviewed_at = now
    db.add(
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type=f"business_memory_fact.{decision.status}",
            target_type="business_memory_fact",
            target_id=str(fact.id),
            details={"status": decision.status, "supersedes_fact_id": str(fact.supersedes_fact_id) if fact.supersedes_fact_id else None},
        )
    )
    if old_fact is not None:
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="business_memory_fact.superseded",
                target_type="business_memory_fact",
                target_id=str(old_fact.id),
                details={"replaced_by_fact_id": str(fact.id)},
            )
        )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Business memory review could not be saved.") from None
    return _fact_response(fact)


@router.delete(
    "/api/companies/{company_id}/conversations/{conversation_id}",
    response_model=ConversationDeletionResponse,
)
def delete_conversation(
    company_id: UUID,
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="conversation:delete"
    )
    try:
        result = db.execute(
            text("SELECT public.delete_conversation(:company_id, :thread_id)"),
            {"company_id": company.id, "thread_id": conversation_id},
        ).scalar_one_or_none()
        if not result or not result.get("deleted"):
            db.rollback()
            raise HTTPException(status_code=404, detail="Conversation not found.")
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="conversation.deleted",
                target_type="conversation",
                target_id=str(conversation_id),
                details={
                    "messages_deleted": int(result.get("messages_deleted", 0)),
                    "summaries_deleted": int(result.get("summaries_deleted", 0)),
                    "facts_deleted": int(result.get("facts_deleted", 0)),
                },
            )
        )
        db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Conversation deletion is temporarily unavailable.") from None
    return ConversationDeletionResponse(
        conversation_id=str(conversation_id),
        deleted=True,
        messages_deleted=int(result.get("messages_deleted", 0)),
        summaries_deleted=int(result.get("summaries_deleted", 0)),
        facts_deleted=int(result.get("facts_deleted", 0)),
    )


@router.post(
    "/api/companies/{company_id}/conversations/purge-expired",
    response_model=ConversationPurgeResponse,
)
def purge_expired_company_conversations(
    company_id: UUID,
    payload: ConversationPurgeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:manage"
    )
    try:
        result = db.execute(
            text("SELECT public.purge_expired_conversations(:company_id, :batch_size)"),
            {"company_id": company.id, "batch_size": payload.batch_size},
        ).scalar_one_or_none()
        if result is None:
            db.rollback()
            raise HTTPException(status_code=403, detail="Retention purge is not authorized.")
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="conversation.retention_purge",
                target_type="company",
                target_id=str(company.id),
                details={
                    "threads_deleted": int(result.get("threads_deleted", 0)),
                    "messages_deleted": int(result.get("messages_deleted", 0)),
                    "summaries_deleted": int(result.get("summaries_deleted", 0)),
                    "facts_deleted": int(result.get("facts_deleted", 0)),
                    "has_more": bool(result.get("has_more", False)),
                },
            )
        )
        db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Retention purge is temporarily unavailable.") from None
    return ConversationPurgeResponse(
        threads_deleted=int(result.get("threads_deleted", 0)),
        messages_deleted=int(result.get("messages_deleted", 0)),
        summaries_deleted=int(result.get("summaries_deleted", 0)),
        facts_deleted=int(result.get("facts_deleted", 0)),
        has_more=bool(result.get("has_more", False)),
    )


@router.delete(
    "/api/companies/{company_id}/conversations/{conversation_id}",
    response_model=ConversationDeletionResponse,
)
def delete_conversation(
    company_id: UUID,
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="conversation:delete"
    )
    try:
        result = db.execute(
            text("SELECT public.delete_conversation(:company_id, :thread_id)"),
            {"company_id": company.id, "thread_id": conversation_id},
        ).scalar_one_or_none()
        if not result or not result.get("deleted"):
            db.rollback()
            raise HTTPException(status_code=404, detail="Conversation not found.")
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="conversation.deleted",
                target_type="conversation",
                target_id=str(conversation_id),
                details={
                    "messages_deleted": int(result.get("messages_deleted", 0)),
                    "summaries_deleted": int(result.get("summaries_deleted", 0)),
                    "facts_deleted": int(result.get("facts_deleted", 0)),
                },
            )
        )
        db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Conversation deletion is temporarily unavailable.") from None
    return ConversationDeletionResponse(
        conversation_id=str(conversation_id),
        deleted=True,
        messages_deleted=int(result.get("messages_deleted", 0)),
        summaries_deleted=int(result.get("summaries_deleted", 0)),
        facts_deleted=int(result.get("facts_deleted", 0)),
    )


@router.post(
    "/api/companies/{company_id}/conversations/purge-expired",
    response_model=ConversationPurgeResponse,
)
def purge_expired_company_conversations(
    company_id: UUID,
    payload: ConversationPurgeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="memory:manage"
    )
    try:
        result = db.execute(
            text("SELECT public.purge_expired_conversations(:company_id, :batch_size)"),
            {"company_id": company.id, "batch_size": payload.batch_size},
        ).scalar_one_or_none()
        if result is None:
            db.rollback()
            raise HTTPException(status_code=403, detail="Retention purge is not authorized.")
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="conversation.retention_purge",
                target_type="company",
                target_id=str(company.id),
                details={
                    "threads_deleted": int(result.get("threads_deleted", 0)),
                    "messages_deleted": int(result.get("messages_deleted", 0)),
                    "summaries_deleted": int(result.get("summaries_deleted", 0)),
                    "facts_deleted": int(result.get("facts_deleted", 0)),
                    "has_more": bool(result.get("has_more", False)),
                },
            )
        )
        db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Retention purge is temporarily unavailable.") from None
    return ConversationPurgeResponse(
        threads_deleted=int(result.get("threads_deleted", 0)),
        messages_deleted=int(result.get("messages_deleted", 0)),
        summaries_deleted=int(result.get("summaries_deleted", 0)),
        facts_deleted=int(result.get("facts_deleted", 0)),
        has_more=bool(result.get("has_more", False)),
    )
