"""Public UI configuration and authenticated company selector."""
from __future__ import annotations

import logging
import os
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Company, Membership, User
from app.db.session import get_db
from app.security.authorization import get_current_user


logger = logging.getLogger(__name__)

router = APIRouter(tags=["profile"])


@router.get("/api/public-config")
def public_config():
    issuer = os.getenv("OIDC_ISSUER", "").strip().rstrip("/")
    audience = os.getenv("OIDC_AUDIENCE", "").strip()
    client_id = os.getenv("VANDAL_PUBLIC_CLIENT_ID", "").strip()
    parsed = urlparse(issuer)
    if issuer and (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise HTTPException(status_code=503, detail="The public sign-in configuration is invalid.")
    return {
        "issuer": issuer,
        "domain": parsed.hostname or "",
        "audience": audience,
        "client_id": client_id,
        "auth_configured": bool(issuer and audience and client_id),
        "pi_live_ai_enabled": os.getenv("PI_APP_LIVE_AI_ENABLED", "false").strip().lower() in {"1", "true"},
    }


@router.get("/api/me/companies")
def list_my_companies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        rows = db.execute(
            select(Membership, Company)
            .join(Company, Company.id == Membership.company_id)
            .where(
                Membership.user_id == current_user.id,
                Membership.is_active.is_(True),
            )
            .order_by(Company.company_name, Company.id)
        ).all()
    except SQLAlchemyError as exc:
        original = getattr(exc, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        logger.error(
            "Company list query failed; error_type=%s sqlstate=%s",
            type(exc).__name__,
            sqlstate or "unknown",
        )
        raise HTTPException(status_code=503, detail="Company list is temporarily unavailable.") from None
    return [
        {
            "id": str(company.id),
            "name": company.company_name,
            "role": membership.role,
        }
        for membership, company in rows
    ]
