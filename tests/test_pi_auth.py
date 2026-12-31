from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Membership, User
from app.routers.pi_auth import PiVerifyRequest, create_pi_session
from app.services.pi_platform import PiVerifiedUser
from app.security.pi_session import PI_SESSION_AUDIENCE, PI_SESSION_ISSUER


def _configure_pi_keys(monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key()
    monkeypatch.setenv(
        "PI_SESSION_PRIVATE_KEY",
        private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode(),
    )
    monkeypatch.setenv(
        "PI_SESSION_PUBLIC_KEY",
        public.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode(),
    )
    monkeypatch.setenv("PI_SESSION_KEY_ID", "pi-test-key")
    return public


def test_pi_session_creates_stable_user_without_company_membership(monkeypatch):
    public_key = _configure_pi_keys(monkeypatch)

    async def verified(_token):
        return PiVerifiedUser(uid="verified-pi-uid", username="pioneer")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    try:
        with Session(engine, expire_on_commit=False) as db:
            first = asyncio.run(create_pi_session(PiVerifyRequest(accessToken="synthetic-pi-token"), db))
            claims = jwt.decode(
                first.access_token,
                public_key,
                algorithms=["RS256"],
                issuer=PI_SESSION_ISSUER,
                audience=PI_SESSION_AUDIENCE,
            )
            assert first.workspace_access is False
            assert first.expires_in == 600
            assert claims["sub"] == "verified-pi-uid"
            user = db.scalar(
                select(User).where(
                    User.issuer == PI_SESSION_ISSUER,
                    User.subject == "verified-pi-uid",
                )
            )
            assert user is not None
            assert db.scalars(select(Membership).where(Membership.user_id == user.id)).all() == []

            second = asyncio.run(create_pi_session(PiVerifyRequest(accessToken="another-synthetic-token"), db))
            second_claims = jwt.decode(
                second.access_token,
                public_key,
                algorithms=["RS256"],
                issuer=PI_SESSION_ISSUER,
                audience=PI_SESSION_AUDIENCE,
            )
            assert second_claims["uid"] == str(user.id)
            assert db.scalars(select(User).where(User.issuer == PI_SESSION_ISSUER)).all() == [user]
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
