from datetime import timezone
import logging
import re
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import Company, Membership, User
from app.db.session import get_db
from app.schemas.company import CompanyContext
from app.security.oidc import require_authenticated_operator


logger = logging.getLogger(__name__)


def _safe_driver_error_message(exc: SQLAlchemyError) -> str:
    """Return a bounded driver diagnostic with connection credentials redacted."""
    original = getattr(exc, "orig", None)
    diagnostic = getattr(getattr(original, "diag", None), "message_primary", None)
    message = str(diagnostic or original or exc)
    message = re.sub(
        r"(?i)(postgres(?:ql)?(?:\+\w+)?://)[^/\s@]+@",
        r"\1[REDACTED]@",
        message,
    )
    message = re.sub(
        r"""(?i)\b(password|passwd|pwd)\s*=\s*('[^']*'|"[^"]*"|[^\s,;]+)""",
        r"\1=[REDACTED]",
        message,
    )
    return message[:500]

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset({
        "draft:generate",
        "company:read",
        "company:update",
        "company:members:read",
        "company:members:manage",
        "company:audit:read",
        "integration:read",
        "integration:manage",
        "integration:data:read",
        "knowledge:read",
        "knowledge:manage",
        "conversation:read",
        "memory:propose",
        "memory:manage",
        "decision:review",
        "conversation:delete",
    }),
    "admin": frozenset({
        "draft:generate",
        "company:read",
        "company:update",
        "company:members:read",
        "company:members:manage",
        "company:audit:read",
        "integration:read",
        "integration:manage",
        "integration:data:read",
        "knowledge:read",
        "knowledge:manage",
        "conversation:read",
        "memory:propose",
        "memory:manage",
        "decision:review",
        "conversation:delete",
    }),
    "employee": frozenset({
        "draft:generate",
        "company:read",
        "integration:read",
        "knowledge:read",
        "conversation:read",
        "memory:propose",
        "conversation:delete",
    }),
}


def _set_rls_context(db: Session, *, setting: str, value: str) -> None:
    """Set transaction-local PostgreSQL context; never persists across pooled requests."""
    if db.get_bind().dialect.name != "postgresql":
        return
    db.execute(select(func.set_config(setting, value, True)))


def get_current_user(
    claims: dict = Depends(require_authenticated_operator),
    db: Session = Depends(get_db),
) -> User:
    issuer = claims.get("iss")
    subject = claims.get("sub")
    if not isinstance(issuer, str) or not isinstance(subject, str) or not issuer or not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.")
    phase = "set_oidc_issuer_context"
    try:
        _set_rls_context(db, setting="app.oidc_issuer", value=issuer)
        phase = "set_oidc_subject_context"
        _set_rls_context(db, setting="app.oidc_subject", value=subject)
        phase = "select_user_by_oidc_identity"
        user = db.scalar(select(User).where(User.issuer == issuer, User.subject == subject))
        if user is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is not provisioned.")
        if issuer == "https://vandal-business.com/identity/pi" and claims.get("uid") != str(user.id):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.")
        if user.status != "active":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
        issued_at = claims.get("iat")
        if not isinstance(issued_at, (int, float)) or isinstance(issued_at, bool):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.")
        if user.token_valid_after is not None:
            cutoff = user.token_valid_after
            if cutoff.tzinfo is None:
                cutoff = cutoff.replace(tzinfo=timezone.utc)
            if float(issued_at) <= cutoff.timestamp():
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Access token predates the latest account status change.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
        phase = "set_authenticated_user_context"
        _set_rls_context(db, setting="app.user_id", value=str(user.id))
    except SQLAlchemyError as exc:
        original = getattr(exc, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        logger.error(
            "Authenticated user lookup failed; phase=%s error_type=%s sqlstate=%s driver_message=%s",
            phase,
            type(exc).__name__,
            sqlstate or "unknown",
            _safe_driver_error_message(exc),
        )
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Account authorization is temporarily unavailable.") from None
    return user


def restore_authenticated_user_context(db: Session, user: User) -> None:
    """Restore transaction-local identity GUCs after an explicit commit."""
    try:
        _set_rls_context(db, setting="app.oidc_issuer", value=user.issuer)
        _set_rls_context(db, setting="app.oidc_subject", value=user.subject)
        _set_rls_context(db, setting="app.user_id", value=str(user.id))
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account authorization is temporarily unavailable.",
        ) from None


def resolve_company_membership(
    *,
    db: Session,
    user: User,
    company_id: UUID | None,
) -> tuple[Company, Membership]:
    try:
        memberships = db.execute(
            select(Membership, Company)
            .join(Company, Company.id == Membership.company_id)
            .where(
                Membership.user_id == user.id,
                Membership.is_active.is_(True),
            )
            .order_by(Membership.company_id)
        ).all()
    except SQLAlchemyError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Company authorization is temporarily unavailable.") from None

    selected: tuple[Company, Membership] | None = None
    if company_id is None:
        if not memberships:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No active company membership.")
        if len(memberships) != 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Select a company when the account has multiple active memberships.",
            )
        membership, company = memberships[0]
        selected = (company, membership)
    else:
        for membership, company in memberships:
            if membership.company_id == company_id:
                selected = (company, membership)
                break

    if selected is None:
        # Do not reveal whether a foreign company exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")

    company, membership = selected
    try:
        _set_rls_context(db, setting="app.company_id", value=str(company.id))
    except SQLAlchemyError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Company authorization is temporarily unavailable.") from None
    return company, membership


def require_company_permission(
    *,
    db: Session,
    user: User,
    company_id: UUID | None,
    permission: str,
) -> tuple[Company, Membership]:
    company, membership = resolve_company_membership(
        db=db,
        user=user,
        company_id=company_id,
    )
    if permission not in ROLE_PERMISSIONS.get(membership.role, frozenset()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")
    return company, membership


def company_context_from_model(company: Company) -> CompanyContext:
    return CompanyContext(
        company_name=company.company_name,
        industry=company.industry,
        description=company.description,
        services=company.services,
        service_area=company.service_area,
        business_hours=company.business_hours,
        policies=company.policies,
        confirmed_facts=company.confirmed_facts,
    )
