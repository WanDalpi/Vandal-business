"""Company-scoped OAuth connections for Google Workspace and Microsoft 365.

Provider tokens are encrypted before persistence and never included in API
responses. This module intentionally exposes no provider write operations.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlencode, urlparse
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse, RedirectResponse

from app.db.models import (
    AuditEvent,
    IntegrationConnection,
    IntegrationCredential,
    IntegrationOAuthTransaction,
    Membership,
    User,
)
from app.db.session import get_db
from app.security.authorization import get_current_user, require_company_permission
from app.services.integration_data import IntegrationProviderError, search_provider_data
from app.security.integration_crypto import (
    IntegrationEncryptionUnavailable,
    decrypt_secret,
    encrypt_secret,
    encryption_is_configured,
)

router = APIRouter(tags=["integrations"])
Provider = Literal["google", "microsoft"]
OAUTH_COOKIE = "vandal_integration_oauth"
OAUTH_TTL_SECONDS = 600


@dataclass(frozen=True)
class ProviderConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    authorization_endpoint: str
    token_endpoint: str
    profile_endpoint: str
    scopes: tuple[str, ...]


PROVIDERS: dict[str, dict[str, object]] = {
    "google": {
        "client_id_env": "GOOGLE_OAUTH_CLIENT_ID",
        "client_secret_env": "GOOGLE_OAUTH_CLIENT_SECRET",
        "redirect_env": "GOOGLE_OAUTH_REDIRECT_URI",
        "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_endpoint": "https://oauth2.googleapis.com/token",
        "profile_endpoint": "https://www.googleapis.com/oauth2/v3/userinfo",
        "scopes": (
            "openid",
            "email",
            "profile",
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/drive.metadata.readonly",
            "https://www.googleapis.com/auth/calendar.readonly",
        ),
    },
    "microsoft": {
        "client_id_env": "MICROSOFT_OAUTH_CLIENT_ID",
        "client_secret_env": "MICROSOFT_OAUTH_CLIENT_SECRET",
        "redirect_env": "MICROSOFT_OAUTH_REDIRECT_URI",
        "authorization_endpoint": "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize",
        "token_endpoint": "https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
        "profile_endpoint": "https://graph.microsoft.com/v1.0/me?$select=id,displayName,mail,userPrincipalName",
        "scopes": ("openid", "profile", "email", "offline_access", "User.Read", "Mail.Read", "Files.Read", "Calendars.Read"),
    },
}


class IntegrationConnectionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    display_name: str
    granted_scopes: list[str]
    status: str
    created_at: datetime
    updated_at: datetime
    last_success_at: datetime | None


class IntegrationCatalogItem(BaseModel):
    provider: str
    display_name: str
    configured: bool
    capabilities: list[str]


def _provider_config(provider: str) -> ProviderConfig:
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise HTTPException(status_code=404, detail="Integration provider is not supported.")
    client_id = os.getenv(str(spec["client_id_env"]), "").strip()
    client_secret = os.getenv(str(spec["client_secret_env"]), "").strip()
    redirect_uri = os.getenv(str(spec["redirect_env"]), "").strip()
    if not client_id or not client_secret or not redirect_uri or not encryption_is_configured():
        raise HTTPException(status_code=503, detail="This integration is not configured yet.")
    parsed = urlparse(redirect_uri)
    expected_path = f"/api/integrations/{provider}/callback"
    if (
        parsed.scheme != "https" and os.getenv("APP_ENV", "production").lower() not in {"development", "test"}
    ) or not parsed.netloc or parsed.username or parsed.password or parsed.path != expected_path or parsed.query or parsed.fragment:
        raise HTTPException(status_code=503, detail="This integration is not configured yet.")
    return ProviderConfig(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        authorization_endpoint=str(spec["authorization_endpoint"]),
        token_endpoint=str(spec["token_endpoint"]),
        profile_endpoint=str(spec["profile_endpoint"]),
        scopes=tuple(spec["scopes"]),
    )


def _set_rls_context(db: Session, *, user_id: UUID | None = None, company_id: UUID | None = None, state_hash: str | None = None) -> None:
    if db.get_bind().dialect.name != "postgresql":
        return
    values = {
        "app.user_id": str(user_id) if user_id else "",
        "app.company_id": str(company_id) if company_id else "",
        "app.integration_oauth_state_hash": state_hash or "",
    }
    for key, value in values.items():
        db.execute(select(func.set_config(key, value, True)))


def _state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _cookie_secure() -> bool:
    return os.getenv("APP_ENV", "production").lower() not in {"development", "test"}


@router.get(
    "/api/companies/{company_id}/integrations/catalog",
    response_model=list[IntegrationCatalogItem],
)
def integration_catalog(
    company_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_company_permission(db=db, user=current_user, company_id=company_id, permission="integration:read")
    result = []
    for provider, spec in PROVIDERS.items():
        try:
            _provider_config(provider)
            configured = True
        except HTTPException:
            configured = False
        result.append(
            IntegrationCatalogItem(
                provider=provider,
                display_name="Google Workspace" if provider == "google" else "Microsoft 365",
                configured=configured,
                capabilities=[],
            )
        )
    return result


@router.get(
    "/api/companies/{company_id}/integrations",
    response_model=list[IntegrationConnectionView],
)
def list_integrations(
    company_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _ = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="integration:read"
    )
    try:
        rows = db.scalars(
            select(IntegrationConnection)
            .where(IntegrationConnection.company_id == company.id)
            .order_by(IntegrationConnection.provider, IntegrationConnection.display_name)
        ).all()
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Connected apps are temporarily unavailable.") from None
    return rows


@router.post("/api/companies/{company_id}/integrations/{provider}/authorize")
def begin_integration_authorization(
    company_id: UUID,
    provider: Provider,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="integration:manage"
    )
    config = _provider_config(provider)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    transaction = IntegrationOAuthTransaction(
        id=uuid4(),
        state_hash=_state_hash(state),
        company_id=company.id,
        user_id=current_user.id,
        provider=provider,
        encrypted_code_verifier=encrypt_secret(verifier),
        redirect_uri=config.redirect_uri,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=OAUTH_TTL_SECONDS),
    )
    try:
        db.add(transaction)
        db.commit()
    except (IntegrityError, SQLAlchemyError):
        db.rollback()
        raise HTTPException(status_code=503, detail="Could not start the secure connection flow.") from None

    params = {
        "client_id": config.client_id,
        "response_type": "code",
        "redirect_uri": config.redirect_uri,
        "response_mode": "query",
        "scope": " ".join(config.scopes),
        "state": state,
        "code_challenge": _pkce_challenge(verifier),
        "code_challenge_method": "S256",
    }
    if provider == "google":
        params.update({"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"})
    response = RedirectResponse(
        url=f"{config.authorization_endpoint}?{urlencode(params)}",
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )
    response.set_cookie(
        OAUTH_COOKIE,
        state,
        max_age=OAUTH_TTL_SECONDS,
        httponly=True,
        secure=_cookie_secure(),
        samesite="lax",
        path="/api/integrations",
    )
    return response



@router.post("/api/companies/{company_id}/integrations/{provider}/authorize-url")
def begin_integration_authorization_url(
    company_id: UUID,
    provider: Provider,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the OAuth URL to the same-origin UI without following a cross-origin fetch redirect."""
    redirect_response = begin_integration_authorization(
        company_id=company_id,
        provider=provider,
        response=Response(),
        current_user=current_user,
        db=db,
    )
    authorization_url = redirect_response.headers.get("location")
    if not authorization_url:
        raise HTTPException(status_code=503, detail="Could not start the secure connection flow.")
    response = JSONResponse(
        {"provider": provider, "authorization_url": authorization_url},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )
    for cookie in redirect_response.headers.getlist("set-cookie"):
        response.headers.append("set-cookie", cookie)
    return response


@router.get("/api/integrations/{provider}/callback")
async def complete_integration_authorization(
    provider: Provider,
    request: Request,
    code: str | None = Query(default=None, min_length=1, max_length=4096),
    state: str | None = Query(default=None, min_length=20, max_length=256),
    error: str | None = Query(default=None, max_length=128),
    db: Session = Depends(get_db),
):
    if error or not code or not state:
        raise HTTPException(status_code=400, detail="The provider authorization was not completed.")
    cookie_state = request.cookies.get(OAUTH_COOKIE, "")
    if not cookie_state or not secrets.compare_digest(cookie_state, state):
        raise HTTPException(status_code=400, detail="The integration authorization could not be verified.")

    config = _provider_config(provider)
    state_hash = _state_hash(state)
    _set_rls_context(db, state_hash=state_hash)
    try:
        transaction = db.scalar(
            select(IntegrationOAuthTransaction)
            .where(
                IntegrationOAuthTransaction.state_hash == state_hash,
                IntegrationOAuthTransaction.provider == provider,
                IntegrationOAuthTransaction.expires_at > datetime.now(timezone.utc),
                IntegrationOAuthTransaction.consumed_at.is_(None),
            )
            .with_for_update()
        )
        if transaction is None:
            raise HTTPException(status_code=400, detail="The integration authorization has expired or was already used.")
        verifier = decrypt_secret(transaction.encrypted_code_verifier)
        transaction.consumed_at = datetime.now(timezone.utc)
        company_id = transaction.company_id
        user_id = transaction.user_id
        redirect_uri = transaction.redirect_uri
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except (SQLAlchemyError, IntegrationEncryptionUnavailable):
        db.rollback()
        raise HTTPException(status_code=503, detail="The secure integration authorization could not be completed.") from None

    if redirect_uri != config.redirect_uri:
        raise HTTPException(status_code=400, detail="The integration redirect configuration changed; reconnect the app.")

    token_data: dict
    profile: dict
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), follow_redirects=False) as client:
            token_response = await client.post(
                config.token_endpoint,
                data={
                    "grant_type": "authorization_code",
                    "client_id": config.client_id,
                    "client_secret": config.client_secret,
                    "code": code,
                    "redirect_uri": config.redirect_uri,
                    "code_verifier": verifier,
                },
                headers={"Accept": "application/json"},
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            if not isinstance(token_data, dict):
                raise ValueError("Invalid provider token response.")
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")
            expires_in = token_data.get("expires_in")
            if (
                not isinstance(access_token, str) or not access_token
                or not isinstance(refresh_token, str) or not refresh_token
                or not isinstance(expires_in, int) or isinstance(expires_in, bool) or expires_in <= 0
            ):
                raise ValueError("Incomplete delegated token response.")
            profile_response = await client.get(
                config.profile_endpoint,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
            profile_response.raise_for_status()
            profile = profile_response.json()
            if not isinstance(profile, dict):
                raise ValueError("Invalid provider profile response.")
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="The provider connection could not be completed. Start the connection again.",
        ) from None

    account_id = profile.get("sub") if provider == "google" else profile.get("id")
    display_name = profile.get("email") if provider == "google" else (
        profile.get("mail") or profile.get("userPrincipalName") or profile.get("displayName")
    )
    if not isinstance(account_id, str) or not account_id or not isinstance(display_name, str) or not display_name:
        raise HTTPException(status_code=502, detail="The provider did not return a usable account identity.")

    granted = token_data.get("scope")
    scopes = granted.split() if isinstance(granted, str) else list(config.scopes)
    _set_rls_context(db, user_id=user_id, company_id=company_id)
    try:
        user = db.get(User, user_id)
        membership = db.scalar(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.company_id == company_id,
                Membership.is_active.is_(True),
                Membership.role.in_(("owner", "admin")),
            )
        )
        if user is None or user.status != "active" or membership is None:
            raise HTTPException(status_code=403, detail="The account no longer has permission to connect company apps.")

        connection = db.scalar(
            select(IntegrationConnection)
            .where(
                IntegrationConnection.company_id == company_id,
                IntegrationConnection.provider == provider,
                IntegrationConnection.provider_account_id == account_id,
            )
            .with_for_update()
        )
        if connection is None:
            connection = IntegrationConnection(
                id=uuid4(),
                company_id=company_id,
                provider=provider,
                provider_account_id=account_id,
                display_name=display_name[:320],
                granted_scopes=scopes,
                status="connected",
                authorized_by_user_id=user_id,
                last_success_at=datetime.now(timezone.utc),
            )
            db.add(connection)
            db.flush()
        else:
            connection.display_name = display_name[:320]
            connection.granted_scopes = scopes
            connection.status = "connected"
            connection.authorized_by_user_id = user_id
            connection.updated_at = datetime.now(timezone.utc)
            connection.last_success_at = datetime.now(timezone.utc)

        credentials = db.get(IntegrationCredential, connection.id)
        encrypted_access = encrypt_secret(access_token)
        encrypted_refresh = encrypt_secret(refresh_token)
        if credentials is None:
            credentials = IntegrationCredential(
                connection_id=connection.id,
                company_id=company_id,
                encrypted_access_token=encrypted_access,
                encrypted_refresh_token=encrypted_refresh,
                token_expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
                key_version="v1",
            )
            db.add(credentials)
        else:
            credentials.encrypted_access_token = encrypted_access
            credentials.encrypted_refresh_token = encrypted_refresh
            credentials.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
            credentials.updated_at = datetime.now(timezone.utc)

        db.add(
            AuditEvent(
                company_id=company_id,
                actor_user_id=user_id,
                event_type="integration.connected",
                target_type="integration_connection",
                target_id=str(connection.id),
                details={"provider": provider, "scope_count": len(scopes)},
            )
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except (IntegrityError, SQLAlchemyError, IntegrationEncryptionUnavailable):
        db.rollback()
        raise HTTPException(status_code=503, detail="The integration could not be stored securely.") from None

    response = Response(
        content='{"status":"connected","message":"The app is connected. You can close this window."}',
        media_type="application/json",
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )
    response.delete_cookie(OAUTH_COOKIE, path="/api/integrations", httponly=True, secure=_cookie_secure(), samesite="lax")
    if os.getenv("VANDAL_PUBLIC_CLIENT_ID", "").strip():
        redirect = RedirectResponse(
            url=f"/app?connected={provider}",
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
        )
        redirect.delete_cookie(
            OAUTH_COOKIE,
            path="/api/integrations",
            httponly=True,
            secure=_cookie_secure(),
            samesite="lax",
        )
        return redirect
    return response


@router.delete("/api/companies/{company_id}/integrations/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_integration(
    company_id: UUID,
    connection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="integration:manage"
    )
    connection = db.scalar(
        select(IntegrationConnection)
        .where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.company_id == company.id,
        )
        .with_for_update()
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connected app not found.")
    try:
        credential = db.get(IntegrationCredential, connection.id)
        if credential is not None:
            db.delete(credential)
        connection.status = "disconnected"
        connection.updated_at = datetime.now(timezone.utc)
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="integration.disconnected",
                target_type="integration_connection",
                target_id=str(connection.id),
                details={"provider": connection.provider, "local_credentials_deleted": True},
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="The app could not be disconnected safely.") from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/companies/{company_id}/integrations/{connection_id}/search")
async def search_connected_application_data(
    company_id: UUID,
    connection_id: UUID,
    kind: Literal["mail", "files"],
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Search bounded mail or file metadata from one authorized company connection."""
    company, _membership = require_company_permission(
        db=db, user=current_user, company_id=company_id, permission="integration:data:read"
    )
    _set_rls_context(db, user_id=current_user.id, company_id=company.id)
    connection = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.company_id == company.id,
            IntegrationConnection.status == "connected",
        )
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Connected app not found.")
    required_scope = {
        ("google", "mail"): "https://www.googleapis.com/auth/gmail.readonly",
        ("google", "files"): "https://www.googleapis.com/auth/drive.metadata.readonly",
        ("microsoft", "mail"): "Mail.Read",
        ("microsoft", "files"): "Files.Read",
    }[(connection.provider, kind)]
    if required_scope not in set(connection.granted_scopes or []):
        raise HTTPException(status_code=403, detail="This connection has not granted the required read capability.")

    credential = db.scalar(
        select(IntegrationCredential)
        .where(
            IntegrationCredential.connection_id == connection.id,
            IntegrationCredential.company_id == company.id,
        )
        .with_for_update()
    )
    if credential is None:
        raise HTTPException(status_code=503, detail="The connected app credentials are unavailable.")
    config = _provider_config(connection.provider)
    now = datetime.now(timezone.utc)
    expiry = credential.token_expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)

    try:
        access_token = decrypt_secret(credential.encrypted_access_token)
        if expiry <= now + timedelta(seconds=60):
            refresh_token = decrypt_secret(credential.encrypted_refresh_token)
            async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), follow_redirects=False) as client:
                refreshed = await client.post(
                    config.token_endpoint,
                    data={
                        "grant_type": "refresh_token",
                        "client_id": config.client_id,
                        "client_secret": config.client_secret,
                        "refresh_token": refresh_token,
                    },
                    headers={"Accept": "application/json"},
                )
                refreshed.raise_for_status()
                token_data = refreshed.json()
            if not isinstance(token_data, dict):
                raise ValueError("Invalid refresh response.")
            new_access = token_data.get("access_token")
            expires_in = token_data.get("expires_in")
            new_refresh = token_data.get("refresh_token", refresh_token)
            if (
                not isinstance(new_access, str) or not new_access
                or not isinstance(new_refresh, str) or not new_refresh
                or not isinstance(expires_in, int) or isinstance(expires_in, bool) or expires_in <= 0
            ):
                raise ValueError("Incomplete refresh response.")
            credential.encrypted_access_token = encrypt_secret(new_access)
            credential.encrypted_refresh_token = encrypt_secret(new_refresh)
            credential.token_expires_at = now + timedelta(seconds=expires_in)
            credential.updated_at = now
            db.commit()
            _set_rls_context(db, user_id=current_user.id, company_id=company.id)
            access_token = new_access

        items = await search_provider_data(
            provider=connection.provider,
            access_token=access_token,
            kind=kind,
            query=q,
            limit=limit,
        )
        connection.last_success_at = datetime.now(timezone.utc)
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=current_user.id,
                event_type="integration.data.read",
                target_type="integration_connection",
                target_id=str(connection.id),
                details={"provider": connection.provider, "capability": kind, "result_count": len(items)},
            )
        )
        db.commit()
    except IntegrationEncryptionUnavailable:
        db.rollback()
        raise HTTPException(status_code=503, detail="The connected app credentials could not be decrypted securely.") from None
    except (httpx.HTTPError, ValueError, TypeError):
        db.rollback()
        raise HTTPException(status_code=502, detail="The connected app could not complete the request. Reconnect it if the problem persists.") from None
    except IntegrationProviderError:
        db.rollback()
        raise HTTPException(status_code=502, detail="The connected app could not complete the request.") from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="Connected app data is temporarily unavailable.") from None
    return {"provider": connection.provider, "kind": kind, "items": items}
