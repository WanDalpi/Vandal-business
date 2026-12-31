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
    """Expose only public SPA settings approved by the backend OAuth client allowlist."""
    issuer = os.getenv("OIDC_ISSUER", "").strip().rstrip("/")
    audience = os.getenv("OIDC_AUDIENCE", "").strip()
    jwks_url = os.getenv("OIDC_JWKS_URL", "").strip()
    client_id = os.getenv("VANDAL_PUBLIC_CLIENT_ID", "").strip()
    pi_signin_client_id = os.getenv("PI_SIGNIN_CLIENT_ID", "").strip()
    pi_signin_redirect_uri = os.getenv("PI_SIGNIN_REDIRECT_URI", "").strip()
    public_app_url = os.getenv("PUBLIC_APP_URL", "").strip()
    pi_domain_validation_key = os.getenv("PI_DOMAIN_VALIDATION_KEY", "").strip()
    allowed_client_ids = {
        item.strip()
        for item in os.getenv("OIDC_ALLOWED_CLIENT_IDS", "").split(",")
        if item.strip()
    }

    issuer_parts = urlparse(issuer)
    jwks_parts = urlparse(jwks_url)

    def valid_https_url(parts):
        return bool(
            parts.scheme == "https"
            and parts.hostname
            and not parts.username
            and not parts.password
            and not parts.query
            and not parts.fragment
        )

    app_parts = urlparse(public_app_url)
    pi_redirect_parts = urlparse(pi_signin_redirect_uri)
    valid_issuer = valid_https_url(issuer_parts)
    valid_jwks = valid_https_url(jwks_parts)
    pi_signin_configured = bool(
        pi_signin_client_id
        and pi_domain_validation_key
        and chr(10) not in pi_domain_validation_key
        and chr(13) not in pi_domain_validation_key
        and len(pi_domain_validation_key) <= 4096
        and len(pi_signin_client_id) <= 256
        and valid_https_url(app_parts)
        and valid_https_url(pi_redirect_parts)
        and app_parts.path in {"", "/"}
        and pi_redirect_parts.netloc == app_parts.netloc
        and pi_redirect_parts.path == "/signin/callback"
    )
    auth_configured = bool(
        valid_issuer
        and valid_jwks
        and audience
        and client_id
        and client_id in allowed_client_ids
        and audience not in allowed_client_ids
    )
    pi_sandbox = os.getenv("PI_APP_SANDBOX", "true").strip().lower() in {"1", "true"}
    return {
        "issuer": issuer if valid_issuer else "",
        "domain": issuer_parts.hostname if valid_issuer else "",
        "audience": audience if auth_configured else "",
        "client_id": client_id if auth_configured else "",
        "auth_configured": auth_configured,
        "pi_signin_client_id": pi_signin_client_id if pi_signin_configured else "",
        "pi_signin_redirect_uri": pi_signin_redirect_uri if pi_signin_configured else "",
        "pi_sandbox": pi_sandbox,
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
