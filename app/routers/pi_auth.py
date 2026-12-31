"""Pi Platform identity verification and explicit account linking."""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import PiIdentityLink, PiIdentityLinkAuditEvent, User
from app.db.session import get_db
from app.security.authorization import _set_rls_context, get_current_user, restore_authenticated_user_context
from app.services.pi_platform import verify_pi_access_token
from app.security.pi_session import PI_SESSION_ISSUER, create_pi_session_token, validate_pi_session_verifier_configuration


router = APIRouter(prefix="/api/pi/auth", tags=["pi-auth"])

_LINK_INTENT_TTL = timedelta(minutes=5)


@dataclass(frozen=True)
class _AuthenticatedUserContext:
    id: object
    issuer: str
    subject: str


def _record_failed_link_attempt(db: Session, user_context: _AuthenticatedUserContext, reason_code: str) -> None:
    """Best-effort append-only audit; restore transaction-local RLS context after rollback."""
    try:
        # A rollback clears PostgreSQL SET LOCAL values established by get_current_user.
        # Re-establish the authenticated identity before writing the user-scoped audit row.
        restore_authenticated_user_context(db, user_context)
        db.add(
            PiIdentityLinkAuditEvent(
                user_id=user_context.id,
                event_type="pi.identity.link_failed",
                outcome="failure",
                details={"provider": "pi_network", "reason_code": reason_code},
                occurred_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    except (SQLAlchemyError, HTTPException):
        db.rollback()



class PiVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accessToken: SecretStr = Field(min_length=1, max_length=8192)


class PiSessionResponse(BaseModel):
    authenticated: bool = True
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    next_step: str = "check_company_membership"


class PiVerifyResponse(BaseModel):
    verified: bool = True
    uid: str
    username: str | None = None
    workspace_access: bool = False
    next_step: str = "account_linking_required"


class PiLinkIntentResponse(BaseModel):
    intent: str
    expires_at: str


class PiLinkStatusResponse(BaseModel):
    linked: bool
    workspace_access: bool = False
    next_step: str


class PiLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: SecretStr = Field(min_length=32, max_length=128)
    accessToken: SecretStr = Field(min_length=1, max_length=8192)
    confirm: bool


class PiLinkResponse(BaseModel):
    linked: bool = True
    provider: str = "pi_network"
    workspace_access: bool = False
    next_step: str = "continue_with_authenticated_vandal_session"


@router.post("/session", response_model=PiSessionResponse)
async def create_pi_session(
    payload: PiVerifyRequest,
    db: Session = Depends(get_db),
) -> PiSessionResponse:
    """Exchange a verified Pi SDK token for a short-lived VANDAL session."""
    # Validate signer configuration before any account row is created.
    validate_pi_session_verifier_configuration()
    pi_user = await verify_pi_access_token(payload.accessToken.get_secret_value())
    try:
        # The issuer and subject are server-derived from the verified Pi /me response.
        # Transaction-local identity context is required by the restricted users RLS policy.
        _set_rls_context(db, setting="app.oidc_issuer", value=PI_SESSION_ISSUER)
        _set_rls_context(db, setting="app.oidc_subject", value=pi_user.uid)
        user = db.scalar(
            select(User).where(User.issuer == PI_SESSION_ISSUER, User.subject == pi_user.uid)
        )
        if user is None:
            user = User(
                issuer=PI_SESSION_ISSUER,
                subject=pi_user.uid,
                email=None,
                display_name=None,
                status="active",
            )
            db.add(user)
            db.flush()
        if user.status != "active":
            db.rollback()
            raise HTTPException(status_code=403, detail="This account is disabled.")
        access_token, expires_in = create_pi_session_token(str(user.id), pi_user.uid)
        db.commit()
        return PiSessionResponse(access_token=access_token, expires_in=expires_in)
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        # A concurrent first login may have inserted the same verified Pi UID.
        db.rollback()
        try:
            _set_rls_context(db, setting="app.oidc_issuer", value=PI_SESSION_ISSUER)
            _set_rls_context(db, setting="app.oidc_subject", value=pi_user.uid)
            user = db.scalar(
                select(User).where(User.issuer == PI_SESSION_ISSUER, User.subject == pi_user.uid)
            )
            if user is None or user.status != "active":
                raise HTTPException(status_code=503, detail="Pi sign-in is temporarily unavailable.")
            access_token, expires_in = create_pi_session_token(str(user.id), pi_user.uid)
            db.commit()
            return PiSessionResponse(access_token=access_token, expires_in=expires_in)
        except HTTPException:
            db.rollback()
            raise
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(status_code=503, detail="Pi sign-in is temporarily unavailable.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Pi sign-in is temporarily unavailable.") from None


@router.post("/verify", response_model=PiVerifyResponse)
async def verify_pi_identity(payload: PiVerifyRequest) -> PiVerifyResponse:
    """Verify Pi identity only; this endpoint never creates a VANDAL session."""
    user = await verify_pi_access_token(payload.accessToken.get_secret_value())
    return PiVerifyResponse(uid=user.uid, username=user.username)


@router.get("/me")
def get_pi_account_info(
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Return only the caller's own verified Pi UID for company invitation setup."""
    if current_user.issuer != PI_SESSION_ISSUER or not current_user.subject:
        raise HTTPException(status_code=403, detail="A verified Pi session is required.")
    return {"pi_uid": current_user.subject}


@router.get("/link-status", response_model=PiLinkStatusResponse)
def get_pi_link_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PiLinkStatusResponse:
    """Return only the current authenticated user's Pi-link state."""
    try:
        linked_id = db.scalar(
            select(PiIdentityLink.id).where(
                PiIdentityLink.user_id == current_user.id,
                PiIdentityLink.pi_uid.is_not(None),
            )
        )
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Pi account status is temporarily unavailable.") from None
    linked = linked_id is not None
    return PiLinkStatusResponse(
        linked=linked,
        next_step="continue_with_authenticated_vandal_session" if linked else "link_pi_identity",
    )


@router.post("/link-intent", response_model=PiLinkIntentResponse)
def create_pi_link_intent(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PiLinkIntentResponse:
    """Create a short-lived, user-bound intent; requires a valid VANDAL OIDC session."""
    now = datetime.now(timezone.utc)
    try:
        existing = db.scalar(
            select(PiIdentityLink).where(
                PiIdentityLink.user_id == current_user.id,
                PiIdentityLink.pi_uid.is_not(None),
            )
        )
        if existing is not None:
            raise HTTPException(status_code=409, detail="A Pi identity is already linked to this account.")
        pending = db.scalar(
            select(PiIdentityLink)
            .where(
                PiIdentityLink.user_id == current_user.id,
                PiIdentityLink.pi_uid.is_(None),
            )
            .with_for_update()
        )
        if pending is not None:
            if pending.expires_at.replace(tzinfo=timezone.utc) > now:
                raise HTTPException(status_code=409, detail="A Pi account-link attempt is already pending.")
            db.delete(pending)
            db.flush()

        raw_intent = secrets.token_urlsafe(32)
        row = PiIdentityLink(
            user_id=current_user.id,
            token_hash=hashlib.sha256(raw_intent.encode("utf-8")).hexdigest(),
            expires_at=now + _LINK_INTENT_TTL,
        )
        db.add(row)
        db.commit()
        return PiLinkIntentResponse(intent=raw_intent, expires_at=row.expires_at.isoformat())
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A Pi account-link attempt is already pending.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Pi account linking is temporarily unavailable.") from None


@router.post("/link", response_model=PiLinkResponse)
async def link_pi_identity(
    payload: PiLinkRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PiLinkResponse:
    """Link a freshly verified Pi identity to the currently authenticated VANDAL user."""
    # Snapshot identity claims before any rollback can expire the ORM user object.
    user_context = _AuthenticatedUserContext(
        id=current_user.id,
        issuer=current_user.issuer,
        subject=current_user.subject,
    )
    if payload.confirm is not True:
        _record_failed_link_attempt(db, user_context, "confirmation_required")
        raise HTTPException(status_code=400, detail="Explicit account-link confirmation is required.")

    # Verify with Pi before opening/locking the database transaction.
    try:
        verified_pi_user = await verify_pi_access_token(payload.accessToken.get_secret_value())
    except HTTPException:
        _record_failed_link_attempt(db, user_context, "pi_verification_failed")
        raise
    token_hash = hashlib.sha256(payload.intent.get_secret_value().encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    try:
        intent = db.scalar(
            select(PiIdentityLink)
            .where(
                PiIdentityLink.user_id == current_user.id,
                PiIdentityLink.token_hash == token_hash,
                PiIdentityLink.pi_uid.is_(None),
                PiIdentityLink.consumed_at.is_(None),
                PiIdentityLink.expires_at > now,
            )
            .with_for_update()
        )
        if intent is None:
            raise HTTPException(status_code=409, detail="The Pi account-link attempt is invalid, expired, or already used.")

        already_linked = db.scalar(
            select(PiIdentityLink).where(
                PiIdentityLink.pi_uid == verified_pi_user.uid,
            )
        )
        if already_linked is not None:
            raise HTTPException(status_code=409, detail="This Pi identity cannot be linked to this account.")

        intent.pi_uid = verified_pi_user.uid
        intent.consumed_at = now
        intent.linked_at = now
        # The audit record is committed atomically with the identity link.
        # It deliberately excludes the raw Pi UID, access token, and intent.
        db.add(
            PiIdentityLinkAuditEvent(
                user_id=current_user.id,
                event_type="pi.identity.linked",
                outcome="success",
                details={"provider": "pi_network"},
                occurred_at=now,
            )
        )
        db.commit()
    except HTTPException:
        db.rollback()
        _record_failed_link_attempt(db, user_context, "link_rejected")
        raise
    except IntegrityError:
        db.rollback()
        _record_failed_link_attempt(db, user_context, "identity_conflict")
        # Avoid disclosing whether the Pi identity belongs to another account.
        raise HTTPException(status_code=409, detail="This Pi identity cannot be linked to this account.") from None
    except SQLAlchemyError:
        db.rollback()
        _record_failed_link_attempt(db, user_context, "database_error")
        raise HTTPException(status_code=503, detail="Pi account linking is temporarily unavailable.") from None

    return PiLinkResponse()
