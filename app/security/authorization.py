from datetime import timezone
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.db.models import Company, Membership, User
from app.db.session import get_db
from app.schemas.company import CompanyContext
from app.security.oidc import require_authenticated_operator


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset({
        "draft:generate", "company:read", "company:update",
        "company:members:read", "company:members:manage",
        "company:audit:read", "knowledge:read", "knowledge:manage",
    }),
    "admin": frozenset({
        "draft:generate", "company:read", "company:update",
        "company:members:read", "company:members:manage",
        "company:audit:read", "knowledge:read", "knowledge:manage",
    }),
    "employee": frozenset({
        "draft:generate", "company:read", "knowledge:read",
    }),
}
