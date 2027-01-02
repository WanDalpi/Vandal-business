"""Secure first-workspace bootstrap for verified Pi-only users."""
from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Company, Membership, User
from app.db.session import get_db
from app.security.authorization import _set_rls_context, get_current_user
from app.security.pi_session import PI_SESSION_ISSUER


router = APIRouter(prefix="/api/pi/workspace", tags=["pi-workspace"])


class FirstWorkspaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1, max_length=160)
    industry: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)

    @field_validator("company_name", "industry", "description", mode="before")
    @classmethod
    def trim_text(cls, value):
        if not isinstance(value, str):
            return value
        return value.strip()


class FirstWorkspaceResponse(BaseModel):
    company_id: str
    company_name: str
    role: str = "owner"


@router.post("/first", response_model=FirstWorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_first_workspace(
    payload: FirstWorkspaceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FirstWorkspaceResponse:
    """Create exactly one initial company for a verified Pi identity with no memberships."""
    if current_user.issuer != PI_SESSION_ISSUER or not current_user.subject:
        raise HTTPException(status_code=403, detail="A verified Pi session is required.")

    try:
        # Serialize first-workspace attempts for this account. The unique membership
        # constraint remains the final concurrency guard if another code path races.
        user = db.scalar(
            select(User)
            .where(User.id == current_user.id, User.issuer == PI_SESSION_ISSUER)
            .with_for_update()
        )
        if user is None or user.status != "active" or user.subject != current_user.subject:
            raise HTTPException(status_code=403, detail="A verified active Pi account is required.")

        existing = db.scalar(
            select(Membership.id).where(
                Membership.user_id == user.id,
                Membership.is_active.is_(True),
            ).limit(1)
        )
        if existing is not None:
            raise HTTPException(status_code=409, detail="This account already has an active company workspace.")

        company_id = uuid4()
        _set_rls_context(db, setting="app.company_id", value=str(company_id))
        company = Company(
            id=company_id,
            company_name=payload.company_name,
            industry=payload.industry,
            description=payload.description,
        )
        db.add(company)
        db.flush()

        membership = Membership(
            user_id=user.id,
            company_id=company_id,
            role="owner",
            is_active=True,
        )
        db.add(membership)
        db.flush()

        db.add(
            AuditEvent(
                company_id=company_id,
                actor_user_id=user.id,
                event_type="company.created",
                target_type="company",
                target_id=str(company_id),
                details={"source": "pi_first_workspace_bootstrap"},
            )
        )
        db.commit()
        return FirstWorkspaceResponse(company_id=str(company_id), company_name=company.company_name)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A workspace already exists for this account or the request conflicted.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="The first workspace could not be created. Please retry.") from None
