from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse
import os
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import (
    AuditEvent, BusinessMemoryFact, Company, ConversationMessage, ConversationSummary, ConversationThread, DecisionRun, Invitation, PiInvitation, Membership, User,
)
from app.db.session import get_db
from app.schemas.membership import MemberCreateRequest, MemberUpdateRequest, MemberResponse
from app.schemas.invitation import (
    InvitationAcceptRequest,
    InvitationAcceptedResponse,
    InvitationCreateRequest,
    InvitationCreatedResponse,
    InvitationListItem,
    PiInvitationAcceptRequest,
    PiInvitationCreateRequest,
    PiInvitationCreatedResponse,
    PiInvitationListItem,
)
from app.security.authorization import (
    company_context_from_model,
    get_current_user,
    require_company_permission,
    restore_authenticated_user_context,
)
from app.security.email import normalize_email_address
from app.security.oidc import require_authenticated_operator
from app.security.pi_session import PI_SESSION_ISSUER
from app.security.rate_limit import enforce_rate_limit, close_rate_limit_client
from app.security.token_revocation import TokenRevocationUnavailable, revoke_token
from app.security.transport import application_environment
from app.security.request_limits import UploadRequestBodyLimitMiddleware
from app.routers.knowledge import router as knowledge_router
from app.routers.conversations import router as conversations_router
from app.routers.memory import router as memory_router
from app.routers.decision import router as decision_router
from app.routers.integrations import router as integrations_router
from app.routers.agent import router as agent_router
from app.routers.profile import router as profile_router
from app.routers.pi_auth import router as pi_auth_router
from app.routers.pi_workspace import router as pi_workspace_router
from app.services.conversation_history import conversation_retention_days
from app.schemas.knowledge import KnowledgeSearchHit
from app.schemas.decision import DecisionKnowledgeSource, DecisionMemoryFact, DecisionQualityReview
from app.services.knowledge import (
    KnowledgeProviderError,
    KnowledgeProviderNotConfigured,
    retrieve_knowledge,
)
from app.services.decision_engine import build_decision_plan
from app.services.decision_quality import review_decision_plan, review_employee_answer
from app.services.employee import (
    EmployeeGenerationError,
    MissingAPIKeyError,
    create_employee_draft,
)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate runtime environment and release shared async clients."""
    application_environment()
    try:
        yield
    finally:
        await close_rate_limit_client()


app = FastAPI(
    title="VANDAL BUSINESS API",
    description="API foundation for a multilingual digital business employee.",
    version="0.4.0",
    lifespan=lifespan,
)


app.include_router(knowledge_router)
app.include_router(conversations_router)
app.include_router(memory_router)
app.include_router(decision_router)
app.include_router(integrations_router)
app.include_router(agent_router)
app.include_router(profile_router)
app.include_router(pi_auth_router)
app.include_router(pi_workspace_router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
PI_APP_DIR = Path(__file__).resolve().parent.parent / "pi_app"
app.mount("/pi-app", StaticFiles(directory=str(PI_APP_DIR), html=True), name="pi-app")


@app.get("/app", include_in_schema=False)
def serve_vandal_app():
    issuer = os.getenv("OIDC_ISSUER", "").strip()
    auth_host = urlparse(issuer).hostname
    auth_origin = f"https://{auth_host}" if auth_host else "'none'"
    csp = (
        "default-src 'self'; "
        "script-src 'self' https://cdn.auth0.com; "
        "style-src 'self'; "
        "img-src 'self' data:; "
        f"connect-src 'self' {auth_origin}; "
        f"frame-src {auth_origin}; "
        f"form-action 'self' {auth_origin}; "
        "base-uri 'self'; frame-ancestors 'none'; object-src 'none'"
    )
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": csp,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )



class DraftReplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_message: str = Field(min_length=1, max_length=12000)
    customer_language: str = Field(default="auto", max_length=20, pattern=r"^(?:auto|[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*)$")
    reply_language: str = Field(default="de", max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
    operator_language: str = Field(default="pl", max_length=20, pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
    company_id: UUID | None = None
    conversation_id: UUID | None = None


class DraftReplyResponse(BaseModel):
    understanding: str
    suggested_reply: str
    operator_note: str
    missing_information: list[str]
    risk_flags: list[str]
    requires_human_approval: bool = True
    sent: bool = False
    knowledge_sources: list[KnowledgeSearchHit] = Field(default_factory=list)
    business_memory_facts: list[dict] = Field(default_factory=list)
    conversation_id: str | None = None
    decision_quality_review: DecisionQualityReview | None = None
    answer_quality_review: DecisionQualityReview | None = None
    decision_run_id: str | None = None
    decision_status: str = "pending_review"


def _commit_membership_and_audit(db: Session, event: AuditEvent) -> None:
    """Commit the membership mutation and its audit event as one atomic transaction."""
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Membership conflicts with existing account data.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Membership change could not be saved.",
        ) from None


app.add_middleware(UploadRequestBodyLimitMiddleware)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    rate_limit_response = await enforce_rate_limit(request)
    response = rate_limit_response or await call_next(request)
    if rate_limit_response is None:
        for name, value in getattr(request.state, "rate_limit_headers", {}).items():
            response.headers[name] = value
    response.headers["X-Content-Type-Options"] = "nosniff"
    is_pi_app = request.url.path in {"/", "/pi-app", "/signin/callback"} or request.url.path.startswith("/pi-app/")
    if not is_pi_app:
        response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if is_pi_app:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://sdk.minepi.com; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self' https://api.minepi.com https://sdk.minepi.com; "
            "frame-src https://sdk.minepi.com; "
            "form-action 'self'; base-uri 'self'; "
            "frame-ancestors https://app-cdn.minepi.com; object-src 'none'"
        )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/api/auth/logout")
async def logout(claims: dict = Depends(require_authenticated_operator)):
    """Revoke the presented access token in the shared store."""
    try:
        await revoke_token(claims)
    except TokenRevocationUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Logout could not be completed. Please retry.",
            headers={"Cache-Control": "no-store", "Retry-After": "5"},
        ) from None
    return {"logged_out": True}


@app.get("/validation-key.txt", include_in_schema=False)
def pi_domain_validation_key():
    # Pi Developer Portal provides this public verification value after app-domain setup.
    # It is deliberately supplied by the operator and never hard-coded in the repository.
    validation_key = os.getenv("PI_DOMAIN_VALIDATION_KEY", "").strip()
    if not validation_key or "\n" in validation_key or "\r" in validation_key or len(validation_key) > 4096:
        raise HTTPException(status_code=404, detail="Pi domain verification is not configured.")
    return PlainTextResponse(
        validation_key,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@app.get("/signin/callback", include_in_schema=False)
@app.get("/", include_in_schema=False)
def serve_pi_workspace_root():
    """Serve the Pi workspace at the root domain required by Pi Developer Portal."""
    index_path = PI_APP_DIR / "index.html"
    html = index_path.read_text(encoding="utf-8")
    # Keep the existing /pi-app/ asset paths and OAuth callback valid at the root URL.
    html = html.replace("<head>", '<head>\n  <base href="/pi-app/">', 1)
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})


@app.get("/health", include_in_schema=False)
def health_check():
    return {
        "project": "VANDAL BUSINESS",
        "employee": "VANDAL",
        "status": "running",
        "version": "0.4.0",
    }


@app.post(
    "/api/draft-reply",
    response_model=DraftReplyResponse,
)
def draft_reply(
    payload: DraftReplyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=payload.company_id,
        permission="draft:generate",
    )
    company_context = company_context_from_model(company)
    try:
        retention_days = conversation_retention_days()
    except ValueError:
        raise HTTPException(status_code=503, detail="Conversation retention policy is not configured safely.") from None
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(status_code=503, detail="AI provider is not configured.")

    conversation_history: list[dict[str, str]] = []
    approved_conversation_summary = None
    if payload.conversation_id is not None:
        now = datetime.now(timezone.utc)
        try:
            thread = db.scalar(
                select(ConversationThread).where(
                    ConversationThread.id == payload.conversation_id,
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
            previous = db.scalars(
                select(ConversationMessage)
                .where(
                    ConversationMessage.thread_id == thread.id,
                    ConversationMessage.company_id == company.id,
                )
                .order_by(ConversationMessage.sequence_number.desc())
                .limit(20)
            ).all()
            remaining = 12000
            selected: list[dict[str, str]] = []
            for message in previous:
                if remaining <= 0:
                    break
                content = message.content[:remaining]
                selected.append({"role": message.sender_type, "content": content})
                remaining -= len(content)
            conversation_history = list(reversed(selected))
            approved_conversation_summary = db.scalar(
                select(ConversationSummary)
                .where(
                    ConversationSummary.company_id == company.id,
                    ConversationSummary.conversation_id == payload.conversation_id,
                    ConversationSummary.status == "approved",
                    ConversationSummary.expires_at > now,
                )
                .order_by(ConversationSummary.created_at.desc())
                .limit(1)
            )
        except HTTPException:
            db.rollback()
            raise
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(status_code=503, detail="Conversation history is temporarily unavailable.") from None

    try:
        approved_memory_rows = db.scalars(
            select(BusinessMemoryFact)
            .where(
                BusinessMemoryFact.company_id == company.id,
                BusinessMemoryFact.status == "approved",
                BusinessMemoryFact.expires_at > datetime.now(timezone.utc),
                BusinessMemoryFact.valid_from <= datetime.now(timezone.utc),
                (BusinessMemoryFact.valid_until.is_(None) | (BusinessMemoryFact.valid_until > datetime.now(timezone.utc))),
            )
            .order_by(BusinessMemoryFact.created_at.desc())
            .limit(30)
        ).all()
        business_memory_facts = [
            {
                "fact_id": str(fact.id),
                "fact_text": fact.fact_text,
                "category": fact.category,
                "scope": fact.scope,
                "valid_from": fact.valid_from.isoformat(),
                "valid_until": fact.valid_until.isoformat() if fact.valid_until else None,
                "source_type": fact.source_type,
                "source_conversation_id": str(fact.source_conversation_id) if fact.source_conversation_id else None,
                "source_message_ids": [str(value) for value in (fact.source_message_ids or [])],
            }
            for fact in approved_memory_rows
        ]
        knowledge_sources = retrieve_knowledge(
            db,
            company_id=company.id,
            query=payload.customer_message,
            limit=5,
        )
        decision_plan = build_decision_plan(payload.customer_message, company_context.model_dump())
        decision_plan.knowledge_sources = [
            DecisionKnowledgeSource(
                document_id=source.document_id,
                title=source.title,
                excerpt=source.excerpt,
                similarity=source.similarity,
                chunk_index=source.chunk_index,
            )
            for source in knowledge_sources
        ]
        decision_plan.knowledge_status = "available" if knowledge_sources else "empty"
        decision_plan.approved_memory_facts = [
            DecisionMemoryFact(
                fact_id=str(fact.id),
                fact_text=fact.fact_text,
                category=fact.category,
                confidence=float(fact.confidence),
            )
            for fact in approved_memory_rows
        ]
        decision_plan.quality_review = review_decision_plan(
            decision_plan, decision_plan.knowledge_sources
        )
        # Release the DB transaction/connection before the external model call.
        db.commit()
    except KnowledgeProviderNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Company knowledge search is not configured.",
        ) from None
    except KnowledgeProviderError:
        raise HTTPException(
            status_code=502,
            detail="Company knowledge search is temporarily unavailable.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Company knowledge search is temporarily unavailable.",
        ) from None

    try:
        draft = create_employee_draft(
            customer_message=payload.customer_message,
            customer_language=payload.customer_language,
            reply_language=payload.reply_language,
            operator_language=payload.operator_language,
            company_context=company_context,
            knowledge_context=[source.model_dump() for source in knowledge_sources],
            conversation_history=conversation_history,
            conversation_summary=approved_conversation_summary.summary_text if approved_conversation_summary else None,
            approved_memory_facts=business_memory_facts,
        )
    except MissingAPIKeyError:
        raise HTTPException(
            status_code=503,
            detail="AI provider is not configured.",
        ) from None
    except EmployeeGenerationError:
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely prepare a draft. Please try again.",
        ) from None

    answer_quality_review = review_employee_answer(
        decision_plan, draft, decision_plan.knowledge_sources
    )

    # db.commit() above released the connection before the model call and
    # cleared transaction-local RLS context. Revalidate membership and restore
    # company/user GUCs before writing the conversation turn.
    restore_authenticated_user_context(db, current_user)
    company, membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company.id,
        permission="draft:generate",
    )
    now = datetime.now(timezone.utc)
    try:
        decision_run_id = uuid4()
        decision_plan_snapshot = decision_plan.model_dump(
            mode="json", exclude={"decision_run_id"}
        )
        decision_plan_snapshot["answer_quality_review"] = answer_quality_review.model_dump(mode="json")
        decision_run = DecisionRun(
            id=decision_run_id,
            company_id=company.id,
            created_by_user_id=current_user.id,
            task_type=decision_plan.task_type.value,
            confidence=decision_plan.confidence,
            procedure_code=decision_plan.procedure_code,
            plan_data=decision_plan_snapshot,
            quality_data=decision_plan.quality_review.model_dump(mode="json"),
            status="pending_review",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=retention_days),
        )
        db.add(decision_run)
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="decision.draft_generated",
                target_type="decision_run",
                target_id=str(decision_run.id),
                details={
                    "task_type": decision_plan.task_type.value,
                    "procedure_code": decision_plan.procedure_code,
                    "plan_quality_passed": decision_plan.quality_review.passed,
                    "answer_quality_passed": answer_quality_review.passed,
                },
            )
        )

        if payload.conversation_id is not None:
            thread = db.scalar(
                select(ConversationThread)
                .where(
                    ConversationThread.id == payload.conversation_id,
                    ConversationThread.company_id == company.id,
                    ConversationThread.expires_at > now,
                    *(
                        [ConversationThread.created_by_user_id == current_user.id]
                        if membership.role == "employee" else []
                    ),
                )
            )
            if thread is None:
                raise HTTPException(status_code=409, detail="Conversation expired while the draft was being prepared.")
        else:
            thread = ConversationThread(
                id=uuid4(),
                company_id=company.id,
                created_by_user_id=current_user.id,
                title=f"Conversation {now.strftime('%Y-%m-%d %H:%M UTC')}",
                created_at=now,
                expires_at=now + timedelta(days=retention_days),
            )
            db.add(thread)
            db.flush()

        last_sequence = db.scalar(
            select(func.max(ConversationMessage.sequence_number)).where(
                ConversationMessage.thread_id == thread.id,
                ConversationMessage.company_id == company.id,
            )
        ) or 0
        assistant_content = draft.model_dump_json()
        if len(assistant_content) > 40000:
            raise HTTPException(status_code=502, detail="Generated draft exceeded the safe history size.")
        source_metadata = [source.model_dump() for source in knowledge_sources]
        db.add_all([
            ConversationMessage(
                id=uuid4(), company_id=company.id, thread_id=thread.id,
                actor_user_id=current_user.id, sender_type="customer",
                sequence_number=last_sequence + 1, content=payload.customer_message,
                metadata_json={"language": payload.customer_language},
            ),
            ConversationMessage(
                id=uuid4(), company_id=company.id, thread_id=thread.id,
                actor_user_id=current_user.id, sender_type="assistant",
                sequence_number=last_sequence + 2, content=assistant_content,
                metadata_json={
                    "knowledge_sources": source_metadata,
                    "reply_language": payload.reply_language,
                    "operator_language": payload.operator_language,
                    "conversation_summary_id": str(approved_conversation_summary.id) if approved_conversation_summary else None,
                    "business_memory_fact_ids": [fact["fact_id"] for fact in business_memory_facts],
                    "decision_task_type": decision_plan.task_type.value,
                    "decision_procedure_code": decision_plan.procedure_code,
                    "decision_run_id": str(decision_run.id),
                    "decision_quality_review": decision_plan.quality_review.model_dump(mode="json"),
                    "answer_quality_review": answer_quality_review.model_dump(mode="json"),
                },
            ),
        ])
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="conversation.turn_recorded",
                target_type="conversation_thread",
                target_id=str(thread.id),
                details={
                    "message_count": 2,
                    "knowledge_source_ids": [source.document_id for source in knowledge_sources],
                    "business_memory_fact_ids": [fact["fact_id"] for fact in business_memory_facts],
                    "conversation_summary_id": str(approved_conversation_summary.id) if approved_conversation_summary else None,
                },
            )
        )
        db.commit()
        conversation_id = str(thread.id)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conversation changed concurrently; retry the draft.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Conversation history could not be saved.") from None

    return DraftReplyResponse(
        **draft.model_dump(),
        requires_human_approval=True,
        sent=False,
        knowledge_sources=knowledge_sources,
        business_memory_facts=business_memory_facts,
        conversation_id=conversation_id,
        decision_quality_review=decision_plan.quality_review,
        answer_quality_review=answer_quality_review,
        decision_run_id=str(decision_run.id),
        decision_status=decision_run.status,
    )


@app.get("/api/companies/{company_id}")
def read_company(
    company_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _ = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:read",
    )
    return company_context_from_model(company).model_dump()


@app.get("/api/companies/{company_id}/members", response_model=list[MemberResponse])
def list_company_members(
    company_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:read",
    )
    memberships = db.scalars(
        select(Membership)
        .where(Membership.company_id == company_id)
        .order_by(Membership.created_at, Membership.id)
    ).all()
    return [
        MemberResponse(user_id=item.user_id, role=item.role, active=item.is_active)
        for item in memberships
    ]


@app.post(
    "/api/companies/{company_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_company_member(
    company_id: UUID,
    payload: MemberCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, actor_membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    if actor_membership.role != "owner" and payload.role != "employee":
        raise HTTPException(status_code=403, detail="Only an owner can grant admin or owner roles.")

    _set_invitation_rls_context(db, setting="app.target_user_id", value=str(payload.user_id))
    target_user = db.scalar(
        select(User).where(User.id == payload.user_id, User.status == "active")
    )
    if target_user is None:
        raise HTTPException(status_code=404, detail="Active user not found.")

    existing = db.scalar(
        select(Membership).where(
            Membership.user_id == payload.user_id,
            Membership.company_id == company.id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="User already has a membership in this company.")

    membership = Membership(
        user_id=payload.user_id,
        company_id=company.id,
        role=payload.role,
        is_active=True,
    )
    db.add(membership)
    response = MemberResponse(
        user_id=membership.user_id,
        role=membership.role,
        active=membership.is_active,
    )
    _commit_membership_and_audit(
        db,
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="membership.created",
            target_type="membership",
            target_id=str(payload.user_id),
            details={"role": payload.role, "active": True},
        ),
    )
    return response


@app.patch(
    "/api/companies/{company_id}/members/{member_user_id}",
    response_model=MemberResponse,
)
def update_company_member(
    company_id: UUID,
    member_user_id: UUID,
    payload: MemberUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, actor_membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    active_owner_rows = db.scalars(
        select(Membership)
        .where(
            Membership.company_id == company.id,
            Membership.role == "owner",
            Membership.is_active.is_(True),
        )
        .order_by(Membership.id)
        .with_for_update()
    ).all()
    target = db.scalar(
        select(Membership)
        .where(
            Membership.company_id == company.id,
            Membership.user_id == member_user_id,
        )
        .with_for_update()
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Company member not found.")

    new_role = payload.role if payload.role is not None else target.role
    new_active = payload.active if payload.active is not None else target.is_active

    if actor_membership.role != "owner":
        if target.role != "employee" or new_role != "employee":
            raise HTTPException(status_code=403, detail="Admins may manage employee memberships only.")

    if target.role == "owner" and target.is_active and (new_role != "owner" or not new_active):
        if len(active_owner_rows) <= 1:
            raise HTTPException(status_code=409, detail="A company must retain at least one active owner.")

    old_role = target.role
    old_active = target.is_active
    if new_role == old_role and new_active == old_active:
        return MemberResponse(user_id=target.user_id, role=target.role, active=target.is_active)

    target.role = new_role
    target.is_active = new_active
    response = MemberResponse(
        user_id=target.user_id,
        role=target.role,
        active=target.is_active,
    )
    _commit_membership_and_audit(
        db,
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="membership.updated",
            target_type="membership",
            target_id=str(member_user_id),
            details={
                "old_role": old_role,
                "new_role": new_role,
                "old_active": old_active,
                "new_active": new_active,
            },
        ),
    )
    return response



def _set_invitation_rls_context(db: Session, *, setting: str, value: str) -> None:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.set_config(setting, value, True)))


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _commit_invitation_and_audit(db: Session, event: AuditEvent, *, conflict_detail: str) -> None:
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=conflict_detail) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Invitation change could not be saved.",
        ) from None


@app.get("/api/companies/{company_id}/audit-events")
def list_company_audit_events(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:audit:read",
    )
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.company_id == company_id)
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": str(event.id),
            "event_type": event.event_type,
            "actor_user_id": str(event.actor_user_id),
            "target_type": event.target_type,
            "target_id": event.target_id,
            "details": event.details,
            "occurred_at": event.occurred_at.isoformat(),
        }
        for event in events
    ]


@app.post(
    "/api/companies/{company_id}/invitations",
    response_model=InvitationCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_company_invitation(
    company_id: UUID,
    payload: InvitationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, actor_membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    if actor_membership.role != "owner" and payload.role != "employee":
        raise HTTPException(status_code=403, detail="Only an owner can invite an admin.")

    # Serialize invitation creation per company so concurrent requests cannot
    # both pass the pending-invitation check for the same email.
    db.scalar(
        select(Company.id)
        .where(Company.id == company.id)
        .with_for_update()
    )
    now = datetime.now(timezone.utc)
    pending = db.scalar(
        select(Invitation).where(
            Invitation.company_id == company.id,
            Invitation.invited_email == payload.email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
        )
    )
    if pending is not None:
        raise HTTPException(status_code=409, detail="A pending invitation already exists for this email.")

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = now + timedelta(hours=72)
    invitation_id = uuid4()
    invitation = Invitation(
        id=invitation_id,
        company_id=company.id,
        invited_by_user_id=current_user.id,
        invited_email=payload.email,
        role=payload.role,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    db.add(invitation)
    response = InvitationCreatedResponse(
        invitation_id=invitation_id,
        email=payload.email,
        role=payload.role,
        invitation_token=raw_token,
        expires_at=expires_at.isoformat(),
    )
    _commit_invitation_and_audit(
        db,
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="invitation.created",
            target_type="invitation",
            target_id=str(invitation_id),
            details={"role": payload.role, "expires_at": expires_at.isoformat()},
        ),
        conflict_detail="An invitation could not be created because the state changed.",
    )
    return response


@app.get(
    "/api/companies/{company_id}/invitations",
    response_model=list[InvitationListItem],
)
def list_company_invitations(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:read",
    )
    now = datetime.now(timezone.utc)
    invitations = db.scalars(
        select(Invitation)
        .where(Invitation.company_id == company_id)
        .order_by(Invitation.created_at.desc(), Invitation.id.desc())
        .limit(limit)
    ).all()
    results = []
    for invitation in invitations:
        if invitation.accepted_at is not None:
            invite_status = "accepted"
        elif invitation.revoked_at is not None:
            invite_status = "revoked"
        elif _as_utc(invitation.expires_at) <= now:
            invite_status = "expired"
        else:
            invite_status = "pending"
        results.append(
            InvitationListItem(
                invitation_id=invitation.id,
                email=invitation.invited_email,
                role=invitation.role,
                created_at=_as_utc(invitation.created_at).isoformat(),
                expires_at=_as_utc(invitation.expires_at).isoformat(),
                accepted_at=_as_utc(invitation.accepted_at).isoformat() if invitation.accepted_at else None,
                revoked_at=_as_utc(invitation.revoked_at).isoformat() if invitation.revoked_at else None,
                status=invite_status,
            )
        )
    return results


@app.post("/api/companies/{company_id}/invitations/{invitation_id}/revoke")
def revoke_company_invitation(
    company_id: UUID,
    invitation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, actor_membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id,
            Invitation.company_id == company.id,
        )
        .with_for_update()
    )
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    if actor_membership.role != "owner" and invitation.role != "employee":
        raise HTTPException(status_code=403, detail="Admins may revoke employee invitations only.")
    if invitation.accepted_at is not None or invitation.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Invitation is no longer pending.")
    if _as_utc(invitation.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="Invitation has expired.")

    invitation_id_value = invitation.id
    invitation_role = invitation.role
    invitation.revoked_at = datetime.now(timezone.utc)
    _commit_invitation_and_audit(
        db,
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="invitation.revoked",
            target_type="invitation",
            target_id=str(invitation_id_value),
            details={"role": invitation_role},
        ),
        conflict_detail="Invitation state changed before it could be revoked.",
    )
    return {"invitation_id": str(invitation_id_value), "revoked": True}


@app.post(
    "/api/companies/{company_id}/pi-invitations",
    response_model=PiInvitationCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_company_pi_invitation(
    company_id: UUID,
    payload: PiInvitationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, actor_membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    if actor_membership.role != "owner" and payload.role != "employee":
        raise HTTPException(status_code=403, detail="Only an owner can invite a Pi account as admin.")

    db.scalar(select(Company.id).where(Company.id == company.id).with_for_update())
    now = datetime.now(timezone.utc)
    pending = db.scalar(
        select(PiInvitation).where(
            PiInvitation.company_id == company.id,
            PiInvitation.pi_uid == payload.pi_uid,
            PiInvitation.accepted_at.is_(None),
            PiInvitation.revoked_at.is_(None),
            PiInvitation.expires_at > now,
        )
    )
    if pending is not None:
        raise HTTPException(status_code=409, detail="A pending invitation already exists for this Pi account.")

    raw_token = secrets.token_urlsafe(32)
    invitation_id = uuid4()
    expires_at = now + timedelta(hours=72)
    db.add(
        PiInvitation(
            id=invitation_id,
            company_id=company.id,
            invited_by_user_id=current_user.id,
            pi_uid=payload.pi_uid,
            role=payload.role,
            token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
            expires_at=expires_at,
        )
    )
    _commit_invitation_and_audit(
        db,
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="pi.invitation.created",
            target_type="pi_invitation",
            target_id=str(invitation_id),
            details={"role": payload.role, "expires_at": expires_at.isoformat()},
        ),
        conflict_detail="A Pi invitation could not be created because the state changed.",
    )
    return PiInvitationCreatedResponse(
        invitation_id=invitation_id,
        pi_uid=payload.pi_uid,
        role=payload.role,
        invitation_token=raw_token,
        expires_at=expires_at.isoformat(),
    )


@app.get(
    "/api/companies/{company_id}/pi-invitations",
    response_model=list[PiInvitationListItem],
)
def list_company_pi_invitations(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    now = datetime.now(timezone.utc)
    invitations = db.scalars(
        select(PiInvitation)
        .where(PiInvitation.company_id == company_id)
        .order_by(PiInvitation.created_at.desc(), PiInvitation.id.desc())
        .limit(limit)
    ).all()
    results = []
    for invitation in invitations:
        if invitation.accepted_at is not None:
            invite_status = "accepted"
        elif invitation.revoked_at is not None:
            invite_status = "revoked"
        elif _as_utc(invitation.expires_at) <= now:
            invite_status = "expired"
        else:
            invite_status = "pending"
        results.append(
            PiInvitationListItem(
                invitation_id=invitation.id,
                pi_uid=invitation.pi_uid,
                role=invitation.role,
                created_at=_as_utc(invitation.created_at).isoformat(),
                expires_at=_as_utc(invitation.expires_at).isoformat(),
                accepted_at=_as_utc(invitation.accepted_at).isoformat() if invitation.accepted_at else None,
                revoked_at=_as_utc(invitation.revoked_at).isoformat() if invitation.revoked_at else None,
                status=invite_status,
            )
        )
    return results


@app.post("/api/companies/{company_id}/pi-invitations/{invitation_id}/revoke")
def revoke_company_pi_invitation(
    company_id: UUID,
    invitation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, actor_membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="company:members:manage",
    )
    invitation = db.scalar(
        select(PiInvitation)
        .where(PiInvitation.id == invitation_id, PiInvitation.company_id == company.id)
        .with_for_update()
    )
    if invitation is None:
        raise HTTPException(status_code=404, detail="Pi invitation not found.")
    if actor_membership.role != "owner" and invitation.role != "employee":
        raise HTTPException(status_code=403, detail="Admins may revoke employee Pi invitations only.")
    if invitation.accepted_at is not None or invitation.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Pi invitation is no longer pending.")
    if _as_utc(invitation.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="Pi invitation has expired.")

    invitation_id_value = invitation.id
    invitation_role = invitation.role
    invitation.revoked_at = datetime.now(timezone.utc)
    _commit_invitation_and_audit(
        db,
        AuditEvent(
            company_id=company.id,
            actor_user_id=current_user.id,
            event_type="pi.invitation.revoked",
            target_type="pi_invitation",
            target_id=str(invitation_id_value),
            details={"role": invitation_role},
        ),
        conflict_detail="Pi invitation state changed before it could be revoked.",
    )
    return {"invitation_id": str(invitation_id_value), "revoked": True}


@app.post(
    "/api/pi/invitations/accept",
    response_model=InvitationAcceptedResponse,
    status_code=status.HTTP_201_CREATED,
)
def accept_pi_company_invitation(
    payload: PiInvitationAcceptRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # The caller's Pi UID and issuer come from the already-verified VANDAL session.
    if current_user.issuer != PI_SESSION_ISSUER or not current_user.subject:
        raise HTTPException(status_code=403, detail="A verified Pi session is required.")
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    try:
        invitation = db.scalar(
            select(PiInvitation)
            .where(
                PiInvitation.token_hash == token_hash,
                PiInvitation.pi_uid == current_user.subject,
                PiInvitation.accepted_at.is_(None),
                PiInvitation.revoked_at.is_(None),
                PiInvitation.expires_at > now,
            )
            .with_for_update()
        )
        if invitation is None:
            raise HTTPException(status_code=404, detail="Pi invitation not found or no longer valid.")
        _set_invitation_rls_context(db, setting="app.company_id", value=str(invitation.company_id))
        existing_membership = db.scalar(
            select(Membership).where(
                Membership.company_id == invitation.company_id,
                Membership.user_id == current_user.id,
            )
        )
        if existing_membership is not None:
            raise HTTPException(status_code=409, detail="This Pi account already has a membership in the company.")
        membership = Membership(
            company_id=invitation.company_id,
            user_id=current_user.id,
            role=invitation.role,
            is_active=True,
        )
        db.add(membership)
        # Ensure the membership exists in this transaction before the audit
        # insert's RLS policy checks the actor's company membership.
        db.flush()
        invitation.accepted_at = now
        invitation.accepted_by_user_id = current_user.id
        db.add(
            AuditEvent(
                company_id=invitation.company_id,
                actor_user_id=current_user.id,
                event_type="pi.invitation.accepted",
                target_type="pi_invitation",
                target_id=str(invitation.id),
                details={"role": invitation.role},
            )
        )
        response = InvitationAcceptedResponse(
            company_id=invitation.company_id,
            role=invitation.role,
            active=True,
        )
        db.commit()
        return response
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Pi invitation could not be accepted because the account state changed.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Pi invitation acceptance is temporarily unavailable.") from None


@app.post(
    "/api/invitations/accept",
    response_model=InvitationAcceptedResponse,
    status_code=status.HTTP_201_CREATED,
)
def accept_company_invitation(
    payload: InvitationAcceptRequest,
    claims: dict = Depends(require_authenticated_operator),
    db: Session = Depends(get_db),
):
    email = claims.get("email")
    if claims.get("email_verified") is not True or not isinstance(email, str):
        raise HTTPException(status_code=403, detail="A verified identity-provider email is required.")
    normalized_email = normalize_email_address(email)
    if normalized_email is None:
        raise HTTPException(status_code=403, detail="A verified identity-provider email is required.")

    issuer = claims.get("iss")
    subject = claims.get("sub")
    if not isinstance(issuer, str) or not isinstance(subject, str):
        raise HTTPException(status_code=401, detail="Invalid access token.")

    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    try:
        _set_invitation_rls_context(db, setting="app.invited_email", value=normalized_email)
        _set_invitation_rls_context(db, setting="app.oidc_issuer", value=issuer)
        _set_invitation_rls_context(db, setting="app.oidc_subject", value=subject)
        invitation = db.scalar(
            select(Invitation).where(
                Invitation.token_hash == token_hash,
                Invitation.invited_email == normalized_email,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
                Invitation.expires_at > now,
            )
            .with_for_update()
        )
        if invitation is None:
            raise HTTPException(status_code=404, detail="Invitation not found or no longer valid.")

        user = db.scalar(select(User).where(User.issuer == issuer, User.subject == subject))
        if user is not None and user.status != "active":
            raise HTTPException(status_code=403, detail="Account is disabled.")
        if user is None:
            user = User(
                issuer=issuer,
                subject=subject,
                email=normalized_email,
                status="active",
            )
            db.add(user)
            db.flush()
            _set_invitation_rls_context(db, setting="app.user_id", value=str(user.id))
        else:
            _set_invitation_rls_context(db, setting="app.user_id", value=str(user.id))
            user.email = normalized_email
            db.flush()
        _set_invitation_rls_context(db, setting="app.company_id", value=str(invitation.company_id))

        existing_membership = db.scalar(
            select(Membership).where(
                Membership.company_id == invitation.company_id,
                Membership.user_id == user.id,
            )
        )
        if existing_membership is not None:
            raise HTTPException(status_code=409, detail="This account already has a membership in the company.")

        membership = Membership(
            company_id=invitation.company_id,
            user_id=user.id,
            role=invitation.role,
            is_active=True,
        )
        db.add(membership)
        invitation.accepted_at = now
        invitation.accepted_by_user_id = user.id
        response = InvitationAcceptedResponse(
            company_id=invitation.company_id,
            role=membership.role,
            active=membership.is_active,
        )
        db.add(
            AuditEvent(
                company_id=invitation.company_id,
                actor_user_id=user.id,
                event_type="invitation.accepted",
                target_type="invitation",
                target_id=str(invitation.id),
                details={"role": invitation.role},
            )
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Invitation could not be accepted because the account state changed.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Invitation acceptance is temporarily unavailable.") from None

    return response
