from __future__ import annotations

import pytest
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import AuditEvent, Base, Company, Membership, User
from app.routers.pi_workspace import FirstWorkspaceRequest, create_first_workspace
from app.security.pi_session import PI_SESSION_ISSUER


def _database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine


def test_verified_pi_user_can_create_first_workspace_and_owner_membership():
    engine = _database()
    try:
        with Session(engine, expire_on_commit=False) as db:
            user = User(
                issuer=PI_SESSION_ISSUER,
                subject="verified-pi-uid",
                email=None,
                status="active",
            )
            db.add(user)
            db.commit()

            result = create_first_workspace(
                FirstWorkspaceRequest(
                    company_name="  Beispiel GmbH  ",
                    industry="  Handwerk ",
                    description="  Lokaler Betrieb ",
                ),
                current_user=user,
                db=db,
            )

            company = db.get(Company, UUID(result.company_id))
            membership = db.scalar(
                select(Membership).where(
                    Membership.user_id == user.id,
                    Membership.company_id == company.id,
                )
            )
            audit = db.scalar(
                select(AuditEvent).where(
                    AuditEvent.company_id == company.id,
                    AuditEvent.event_type == "company.created",
                )
            )
            assert result.company_name == "Beispiel GmbH"
            assert company.industry == "Handwerk"
            assert company.description == "Lokaler Betrieb"
            assert membership is not None
            assert membership.role == "owner"
            assert membership.is_active is True
            assert audit is not None
            assert audit.actor_user_id == user.id
            assert audit.details == {"source": "pi_first_workspace_bootstrap"}
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_first_workspace_creation_is_rejected_for_non_pi_identity():
    engine = _database()
    try:
        with Session(engine, expire_on_commit=False) as db:
            user = User(
                issuer="https://accounts.example.test/",
                subject="oidc-user",
                email="person@example.test",
                status="active",
            )
            db.add(user)
            db.commit()

            with pytest.raises(HTTPException) as exc:
                create_first_workspace(
                    FirstWorkspaceRequest(company_name="Example", industry="Services"),
                    current_user=user,
                    db=db,
                )
            assert exc.value.status_code == 403
            assert db.scalars(select(Company)).all() == []
            assert db.scalars(select(Membership)).all() == []
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_first_workspace_creation_rejects_account_with_existing_membership():
    engine = _database()
    try:
        with Session(engine, expire_on_commit=False) as db:
            user = User(
                issuer=PI_SESSION_ISSUER,
                subject="already-member-pi-uid",
                email=None,
                status="active",
            )
            company = Company(company_name="Existing", industry="Services")
            db.add_all([user, company])
            db.flush()
            db.add(Membership(user_id=user.id, company_id=company.id, role="employee", is_active=True))
            db.commit()

            with pytest.raises(HTTPException) as exc:
                create_first_workspace(
                    FirstWorkspaceRequest(company_name="Second", industry="Services"),
                    current_user=user,
                    db=db,
                )
            assert exc.value.status_code == 409
            assert db.scalars(select(Company)).all() == [company]
            assert db.scalar(
                select(Membership.id).where(Membership.user_id == user.id)
            ) is not None
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_first_workspace_request_rejects_extra_identity_or_role_fields():
    with pytest.raises(ValueError):
        FirstWorkspaceRequest(
            company_name="Example",
            industry="Services",
            user_id="attacker-controlled",
            role="owner",
        )
