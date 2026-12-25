from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Company, Membership, User
from app.db.session import get_db
from app.schemas.membership import MemberCreateRequest, MemberUpdateRequest, MemberResponse
from app.security.authorization import company_context_from_model, get_current_user, require_company_permission
from app.services.employee import (
    EmployeeGenerationError,
    MissingAPIKeyError,
    create_employee_draft,
)

app = FastAPI(
    title="VANDAL BUSINESS API",
    description="API foundation for a multilingual digital business employee.",
    version="0.4.0",
)


class DraftReplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_message: str = Field(min_length=1, max_length=12000)
    customer_language: str = Field(default="auto", max_length=20)
    reply_language: str = Field(default="de", max_length=20)
    operator_language: str = Field(default="pl", max_length=20)
    company_id: UUID | None = None


class DraftReplyResponse(BaseModel):
    understanding: str
    suggested_reply: str
    operator_note: str
    missing_information: list[str]
    risk_flags: list[str]
    requires_human_approval: bool = True
    sent: bool = False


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


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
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
    company, _membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=payload.company_id,
        permission="draft:generate",
    )
    company_context = company_context_from_model(company)
    try:
        draft = create_employee_draft(
            customer_message=payload.customer_message,
            customer_language=payload.customer_language,
            reply_language=payload.reply_language,
            operator_language=payload.operator_language,
            company_context=company_context,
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

    return DraftReplyResponse(
        **draft.model_dump(),
        requires_human_approval=True,
        sent=False,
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
    # Build the response before commit expires ORM state and transaction-local RLS context.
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
    # Do not lazy-load an expired ORM row after the transaction-local RLS context ends.
    return response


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
