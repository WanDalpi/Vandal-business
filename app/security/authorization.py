from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import Company, Membership, User
from app.db.session import get_db
from app.schemas.company import CompanyContext
from app.security.oidc import require_authenticated_operator


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset({
        "draft:generate",
        "company:read",
        "company:update",
        "company:members:read",
        "company:members:manage",
    }),
    "admin": frozenset({
        "draft:generate",
        "company:read",
        "company:update",
        "company:members:read",
        "company:members:manage",
    }),
    "employee": frozenset({
        "draft:generate",
        "company:read",
    }),
}


def get_current_user(
    claims: dict = Depends(require_authenticated_operator),
    db: Session = Depends(get_db),
) -> User:
    issuer = claims.get("iss")
    subject = claims.get("sub")
    if not isinstance(issuer, str) or not isinstance(subject, str) or not issuer or not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.")
    try:
        user = db.scalar(select(User).where(User.issuer == issuer, User.subject == subject))
    except SQLAlchemyError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Account authorization is temporarily unavailable.") from None
    if user is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is not provisioned.")
    if user.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")
    return user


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

    if company_id is None:
        if not memberships:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No active company membership.")
        if len(memberships) != 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Select a company when the account has multiple active memberships.",
            )
        membership, company = memberships[0]
        return company, membership

    for membership, company in memberships:
        if membership.company_id == company_id:
            return company, membership

    # Do not reveal whether a foreign company exists.
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found.")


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
