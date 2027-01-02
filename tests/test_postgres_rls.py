import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select, text, update, delete
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.security.pi_session import PI_SESSION_ISSUER
from app.routers.pi_workspace import FirstWorkspaceRequest, create_first_workspace

from app.db.models import IntegrationConnection, IntegrationCredential, IntegrationOAuthTransaction, AuditEvent, BusinessMemoryFact, Company, ConversationMessage, ConversationSummary, ConversationThread, DecisionRun, Invitation, PiInvitation, KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentFile, KnowledgeDocumentVersion, Membership, OperatorAuditEvent, User


ADMIN_URL = os.getenv("PG_ADMIN_URL", "").strip()
MIGRATION_URL = os.getenv("MIGRATION_DATABASE_URL", "").strip()
APP_URL = os.getenv("DATABASE_URL", "").strip()
BOOTSTRAP_URL = os.getenv("BOOTSTRAP_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not ADMIN_URL or not MIGRATION_URL or not APP_URL,
    reason="PostgreSQL RLS integration test requires PG_ADMIN_URL, MIGRATION_DATABASE_URL, and DATABASE_URL.",
)


@pytest.fixture
def tenant_records():
    admin_engine = create_engine(ADMIN_URL)
    company_a_id = uuid.uuid4()
    company_b_id = uuid.uuid4()
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()
    coworker_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    pi_user_a_id = uuid.uuid4()
    pi_user_b_id = uuid.uuid4()
    pi_uid_a = f"pi-user-a-{uuid.uuid4()}"
    pi_uid_b = f"pi-user-b-{uuid.uuid4()}"
    pi_invitation_a_id = uuid.uuid4()
    pi_invitation_b_id = uuid.uuid4()
    pi_invitation_admin_id = uuid.uuid4()
    audit_a_id = uuid.uuid4()
    audit_b_id = uuid.uuid4()
    invitation_a_id = uuid.uuid4()
    invitation_b_id = uuid.uuid4()
    invitation_admin_id = uuid.uuid4()
    knowledge_doc_a_id = uuid.uuid4()
    knowledge_doc_b_id = uuid.uuid4()

    with Session(admin_engine) as db:
        company_a = Company(
            id=company_a_id,
            company_name="Tenant A",
            industry="Testing",
            services=[],
            policies=[],
            confirmed_facts={},
        )
        company_b = Company(
            id=company_b_id,
            company_name="Tenant B",
            industry="Testing",
            services=[],
            policies=[],
            confirmed_facts={},
        )
        user_a = User(id=user_a_id, issuer="https://issuer.test/", subject=f"user-a-{user_a_id}", email="invitee-a@example.test")
        user_b = User(id=user_b_id, issuer="https://issuer.test/", subject=f"user-b-{user_b_id}")
        coworker = User(id=coworker_id, issuer="https://issuer.test/", subject=f"coworker-{coworker_id}")
        admin = User(id=admin_id, issuer="https://issuer.test/", subject=f"admin-{admin_id}", email="admin@example.test")
        pi_user_a = User(id=pi_user_a_id, issuer=PI_SESSION_ISSUER, subject=pi_uid_a, status="active")
        pi_user_b = User(id=pi_user_b_id, issuer=PI_SESSION_ISSUER, subject=pi_uid_b, status="active")
        db.add_all([company_a, company_b, user_a, user_b, coworker, admin, pi_user_a, pi_user_b])
        db.flush()
        db.add_all([
            Membership(user_id=user_a_id, company_id=company_a_id, role="owner", is_active=True),
            Membership(user_id=coworker_id, company_id=company_a_id, role="employee", is_active=True),
            Membership(user_id=admin_id, company_id=company_a_id, role="admin", is_active=True),
            Membership(user_id=user_b_id, company_id=company_b_id, role="owner", is_active=True),
            AuditEvent(
                id=audit_a_id, company_id=company_a_id, actor_user_id=user_a_id,
                event_type="test.seeded", target_type="company", target_id=str(company_a_id),
                details={"fixture": True},
            ),
            AuditEvent(
                id=audit_b_id, company_id=company_b_id, actor_user_id=user_b_id,
                event_type="test.seeded", target_type="company", target_id=str(company_b_id),
                details={"fixture": True},
            ),
            Invitation(
                id=invitation_a_id, company_id=company_a_id, invited_by_user_id=user_a_id,
                invited_email="invitee-a@example.test", role="employee",
                token_hash="a" * 64, expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            ),
            Invitation(
                id=invitation_b_id, company_id=company_b_id, invited_by_user_id=user_b_id,
                invited_email="invitee-b@example.test", role="employee",
                token_hash="b" * 64, expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            ),
            Invitation(
                id=invitation_admin_id, company_id=company_a_id, invited_by_user_id=user_a_id,
                invited_email="privileged-invite@example.test", role="admin",
                token_hash="c" * 64, expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            ),
            PiInvitation(
                id=pi_invitation_a_id, company_id=company_a_id, invited_by_user_id=user_a_id,
                pi_uid=pi_uid_a, role="employee", token_hash="d" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            ),
            PiInvitation(
                id=pi_invitation_b_id, company_id=company_b_id, invited_by_user_id=user_b_id,
                pi_uid=pi_uid_b, role="employee", token_hash="e" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            ),
            PiInvitation(
                id=pi_invitation_admin_id, company_id=company_a_id, invited_by_user_id=user_a_id,
                pi_uid=f"pi-admin-{uuid.uuid4()}", role="admin", token_hash="f" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            ),
        ])
        db.add_all([
            KnowledgeDocument(
                id=knowledge_doc_a_id, company_id=company_a_id,
                created_by_user_id=user_a_id, title="Tenant A knowledge",
            ),
            KnowledgeDocument(
                id=knowledge_doc_b_id, company_id=company_b_id,
                created_by_user_id=user_b_id, title="Tenant B knowledge",
            ),
        ])
        db.flush()
        db.add_all([
            KnowledgeDocumentVersion(
                company_id=company_a_id, document_id=knowledge_doc_a_id, version_number=1,
                title="Tenant A knowledge", source_type="manual_text", language="en",
                created_by_user_id=user_a_id, change_note="RLS test fixture",
            ),
            KnowledgeDocumentVersion(
                company_id=company_b_id, document_id=knowledge_doc_b_id, version_number=1,
                title="Tenant B knowledge", source_type="manual_text", language="en",
                created_by_user_id=user_b_id, change_note="RLS test fixture",
            ),
        ])
        db.flush()
        db.add_all([
            KnowledgeChunk(
                company_id=company_a_id, document_id=knowledge_doc_a_id, version_number=1,
                chunk_index=0, content="Private A facts", language="en",
                embedding=[0.01] * 1536,
            ),
            KnowledgeChunk(
                company_id=company_b_id, document_id=knowledge_doc_b_id, version_number=1,
                chunk_index=0, content="Private B facts", language="en",
                embedding=[0.02] * 1536,
            ),
        ])
        db.commit()

    yield {
        "company_a": company_a_id,
        "company_b": company_b_id,
        "user_a": user_a_id,
        "user_b": user_b_id,
        "coworker": coworker_id,
        "admin": admin_id,
        "pi_user_a": pi_user_a_id,
        "pi_user_b": pi_user_b_id,
        "pi_uid_a": pi_uid_a,
        "pi_uid_b": pi_uid_b,
        "pi_invitation_a": pi_invitation_a_id,
        "pi_invitation_b": pi_invitation_b_id,
        "pi_invitation_admin": pi_invitation_admin_id,
        "audit_a": audit_a_id,
        "audit_b": audit_b_id,
        "invitation_a": invitation_a_id,
        "invitation_b": invitation_b_id,
        "invitation_admin": invitation_admin_id,
        "knowledge_doc_a": knowledge_doc_a_id,
        "knowledge_doc_b": knowledge_doc_b_id,
    }

    with Session(admin_engine) as db:
        db.execute(text("ALTER TABLE operator_audit_events DISABLE TRIGGER operator_audit_events_append_only"))
        db.execute(OperatorAuditEvent.__table__.delete().where(OperatorAuditEvent.target_user_id.in_([user_a_id, user_b_id, coworker_id, admin_id])))
        db.execute(text("ALTER TABLE operator_audit_events ENABLE TRIGGER operator_audit_events_append_only"))
        db.execute(KnowledgeChunk.__table__.delete().where(KnowledgeChunk.company_id.in_([company_a_id, company_b_id])))
        db.execute(KnowledgeDocumentFile.__table__.delete().where(KnowledgeDocumentFile.company_id.in_([company_a_id, company_b_id])))
        db.execute(KnowledgeDocumentVersion.__table__.delete().where(KnowledgeDocumentVersion.company_id.in_([company_a_id, company_b_id])))
        db.execute(KnowledgeDocument.__table__.delete().where(KnowledgeDocument.company_id.in_([company_a_id, company_b_id])))
        db.execute(PiInvitation.__table__.delete().where(PiInvitation.company_id.in_([company_a_id, company_b_id])))
        db.execute(Invitation.__table__.delete().where(Invitation.company_id.in_([company_a_id, company_b_id])))
        db.execute(AuditEvent.__table__.delete().where(AuditEvent.company_id.in_([company_a_id, company_b_id])))
        db.execute(
            Membership.__table__.delete().where(
                Membership.company_id.in_([company_a_id, company_b_id])
            )
        )
        db.execute(User.__table__.delete().where(User.id.in_([user_a_id, user_b_id, coworker_id, admin_id, pi_user_a_id, pi_user_b_id])))
        db.execute(Company.__table__.delete().where(Company.id.in_([company_a_id, company_b_id])))
        db.commit()
    admin_engine.dispose()


def _set_context(db: Session, *, user_id: uuid.UUID, company_id: uuid.UUID | None = None):
    db.execute(select(func.set_config("app.user_id", str(user_id), True)))
    if company_id is not None:
        db.execute(select(func.set_config("app.company_id", str(company_id), True)))


def test_application_connection_is_not_a_rls_bypass_role(tenant_records):
    engine = create_engine(APP_URL)
    with engine.connect() as connection:
        privileges = connection.execute(
            text(
                """
                SELECT r.rolsuper, r.rolbypassrls
                FROM pg_roles AS r
                WHERE r.rolname = current_user
                """
            )
        ).one()
        assert privileges.rolsuper is False
        assert privileges.rolbypassrls is False
    engine.dispose()


def test_rls_denies_access_without_context_and_isolates_users(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        assert db.scalars(select(Membership)).all() == []
        assert db.scalars(select(Company)).all() == []
        assert db.scalars(select(AuditEvent)).all() == []

        _set_context(db, user_id=tenant_records["user_a"])
        memberships = db.scalars(select(Membership)).all()
        assert len(memberships) == 1
        assert memberships[0].company_id == tenant_records["company_a"]

        visible_companies = db.scalars(select(Company)).all()
        assert [company.id for company in visible_companies] == [tenant_records["company_a"]]
        db.rollback()
    engine.dispose()


def test_rls_company_context_limits_roster_and_blocks_cross_tenant_writes(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        roster = db.scalars(
            select(Membership).where(Membership.company_id == tenant_records["company_a"])
        ).all()
        assert len(roster) == 3

        foreign_company = db.scalar(
            select(Company).where(Company.id == tenant_records["company_b"])
        )
        assert foreign_company is None

        result = db.execute(
            update(Membership)
            .where(Membership.company_id == tenant_records["company_b"])
            .values(is_active=False)
        )
        assert result.rowcount == 0
        db.rollback()
    engine.dispose()


def test_rls_allows_verified_pi_user_without_membership_to_create_first_workspace(tenant_records):
    engine = create_engine(APP_URL)
    company_id = uuid.uuid4()
    with Session(engine) as db:
        pi_user_id = tenant_records["pi_user_a"]
        db.execute(select(func.set_config("app.user_id", str(pi_user_id), True)))
        db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
        db.execute(select(func.set_config("app.oidc_subject", tenant_records["pi_uid_a"], True)))
        db.execute(select(func.set_config("app.company_id", str(company_id), True)))
        db.add(Company(
            id=company_id,
            company_name="Pi first workspace",
            industry="Testing",
            description="Synthetic RLS integration fixture",
            services=[],
            policies=[],
            confirmed_facts={},
        ))
        db.flush()
        db.add(Membership(
            user_id=pi_user_id,
            company_id=company_id,
            role="owner",
            is_active=True,
        ))
        db.flush()
        db.add(AuditEvent(
            company_id=company_id,
            actor_user_id=pi_user_id,
            event_type="company.created",
            target_type="company",
            target_id=str(company_id),
            details={"source": "pi_first_workspace_bootstrap"},
        ))
        db.commit()
    engine.dispose()

    # Remove the synthetic workspace using the isolated CI admin connection.
    cleanup_engine = create_engine(ADMIN_URL)
    with Session(cleanup_engine) as cleanup:
        cleanup.execute(AuditEvent.__table__.delete().where(AuditEvent.company_id == company_id))
        cleanup.execute(Membership.__table__.delete().where(Membership.company_id == company_id))
        cleanup.execute(Company.__table__.delete().where(Company.id == company_id))
        cleanup.commit()
    cleanup_engine.dispose()


def test_rls_blocks_second_first_workspace_for_pi_user_with_membership(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    with Session(admin_engine) as admin_db:
        admin_db.add(Membership(
            user_id=tenant_records["pi_user_a"],
            company_id=tenant_records["company_a"],
            role="employee",
            is_active=True,
        ))
        admin_db.commit()
    admin_engine.dispose()

    engine = create_engine(APP_URL)
    company_id = uuid.uuid4()
    with Session(engine) as db:
        pi_user_id = tenant_records["pi_user_a"]
        db.execute(select(func.set_config("app.user_id", str(pi_user_id), True)))
        db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
        db.execute(select(func.set_config("app.oidc_subject", tenant_records["pi_uid_a"], True)))
        db.execute(select(func.set_config("app.company_id", str(company_id), True)))
        db.add(Company(
            id=company_id,
            company_name="Unauthorized second workspace",
            industry="Testing",
            services=[],
            policies=[],
            confirmed_facts={},
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_concurrent_first_workspace_requests_create_only_one_company(tenant_records):
    engine = create_engine(APP_URL, pool_size=4, max_overflow=0)
    pi_user_id = tenant_records["pi_user_a"]
    pi_uid = tenant_records["pi_uid_a"]

    def attempt_create():
        with Session(engine, expire_on_commit=False) as db:
            db.execute(select(func.set_config("app.user_id", str(pi_user_id), True)))
            db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
            db.execute(select(func.set_config("app.oidc_subject", pi_uid, True)))
            user = db.scalar(select(User).where(User.id == pi_user_id))
            assert user is not None
            try:
                result = create_first_workspace(
                    FirstWorkspaceRequest(
                        company_name="Concurrent Pi workspace",
                        industry="Testing",
                    ),
                    current_user=user,
                    db=db,
                )
                return ("created", result.company_id)
            except HTTPException as exc:
                return ("rejected", exc.status_code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: attempt_create(), range(2)))

    assert sorted(result[0] for result in results) == ["created", "rejected"]
    created_ids = [uuid.UUID(result[1]) for result in results if result[0] == "created"]
    assert len(created_ids) == 1

    cleanup_engine = create_engine(ADMIN_URL)
    with Session(cleanup_engine) as cleanup:
        cleanup.execute(AuditEvent.__table__.delete().where(AuditEvent.company_id == created_ids[0]))
        cleanup.execute(Membership.__table__.delete().where(Membership.company_id == created_ids[0]))
        cleanup.execute(Company.__table__.delete().where(Company.id == created_ids[0]))
        cleanup.commit()
    cleanup_engine.dispose()
    engine.dispose()


def test_rls_rejects_insert_outside_selected_tenant(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            Company(
                id=uuid.uuid4(),
                company_name="Unauthorized tenant",
                industry="Testing",
                services=[],
                policies=[],
                confirmed_facts={},
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_audit_events_are_tenant_scoped_and_runtime_append_only(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        visible = db.scalars(select(AuditEvent)).all()
        assert [event.id for event in visible] == [tenant_records["audit_a"]]

        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(
                    update(AuditEvent)
                    .where(AuditEvent.id == tenant_records["audit_a"])
                    .values(event_type="audit.tampered")
                )
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(
                    delete(AuditEvent).where(AuditEvent.id == tenant_records["audit_a"])
                )
        db.rollback()
    engine.dispose()


def test_audit_event_insert_requires_selected_company_and_authenticated_actor(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            AuditEvent(
                company_id=tenant_records["company_a"],
                actor_user_id=tenant_records["user_b"],
                event_type="membership.role_changed",
                details={"role": "admin"},
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            AuditEvent(
                company_id=tenant_records["company_b"],
                actor_user_id=tenant_records["user_a"],
                event_type="membership.role_changed",
                details={"role": "admin"},
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            AuditEvent(
                company_id=tenant_records["company_a"],
                actor_user_id=tenant_records["user_a"],
                event_type="membership.role_changed",
                details={"role": "admin"},
            )
        )
        db.commit()
    engine.dispose()


def test_invitation_lookup_is_limited_to_verified_email_context(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        assert db.scalars(select(Invitation)).all() == []
        db.execute(select(func.set_config("app.invited_email", "invitee-a@example.test", True)))
        visible = db.scalars(select(Invitation)).all()
        assert [item.id for item in visible] == [tenant_records["invitation_a"]]
        db.rollback()
    engine.dispose()


def test_invitation_update_is_company_scoped_and_delete_is_denied(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        own = db.execute(
            update(Invitation)
            .where(Invitation.id == tenant_records["invitation_a"])
            .values(revoked_at=datetime.now(timezone.utc))
        )
        assert own.rowcount == 1

        foreign = db.execute(
            update(Invitation)
            .where(Invitation.id == tenant_records["invitation_b"])
            .values(revoked_at=datetime.now(timezone.utc))
        )
        assert foreign.rowcount == 0

        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(
                    delete(Invitation).where(Invitation.id == tenant_records["invitation_a"])
                )
        db.rollback()
    engine.dispose()


def test_invitation_insert_requires_selected_company_and_inviter(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(Invitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["user_b"],
            invited_email="wrong-actor@example.test",
            role="employee",
            token_hash="h" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(Invitation(
            company_id=tenant_records["company_b"],
            invited_by_user_id=tenant_records["user_a"],
            invited_email="wrong-company@example.test",
            role="employee",
            token_hash="d" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(Invitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["user_a"],
            invited_email="valid-invite@example.test",
            role="employee",
            token_hash="e" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        db.commit()
    engine.dispose()


def test_invitation_identity_fields_are_immutable_in_postgresql(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        with pytest.raises(DBAPIError):
            db.execute(
                update(Invitation)
                .where(Invitation.id == tenant_records["invitation_a"])
                .values(token_hash="f" * 64)
            )
        db.rollback()
    engine.dispose()


def test_invitation_terminal_state_cannot_be_reopened(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.execute(select(func.set_config("app.invited_email", "invitee-a@example.test", True)))
        accepted = db.execute(
            update(Invitation)
            .where(Invitation.id == tenant_records["invitation_a"])
            .values(
                accepted_at=datetime.now(timezone.utc),
                accepted_by_user_id=tenant_records["user_a"],
            )
        )
        assert accepted.rowcount == 1
        db.commit()

    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        reopened = db.execute(
            update(Invitation)
            .where(Invitation.id == tenant_records["invitation_a"])
            .values(accepted_at=None, accepted_by_user_id=None)
        )
        assert reopened.rowcount == 0
        db.rollback()
    engine.dispose()


def test_employee_cannot_revoke_company_invitation_at_database_layer(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["coworker"],
            company_id=tenant_records["company_a"],
        )
        result = db.execute(
            update(Invitation)
            .where(Invitation.id == tenant_records["invitation_a"])
            .values(revoked_at=datetime.now(timezone.utc))
        )
        assert result.rowcount == 0
        db.rollback()
    engine.dispose()


def test_employee_cannot_create_invitation_at_database_layer(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["coworker"],
            company_id=tenant_records["company_a"],
        )
        db.add(Invitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["coworker"],
            invited_email="employee-created@example.test",
            role="employee",
            token_hash="g" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_admin_invitation_rls_allows_employee_invites_but_not_admin_invites(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["admin"],
            company_id=tenant_records["company_a"],
        )
        db.add(Invitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["admin"],
            invited_email="admin-created-employee@example.test",
            role="employee",
            token_hash="l" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        db.commit()

    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["admin"],
            company_id=tenant_records["company_a"],
        )
        db.add(Invitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["admin"],
            invited_email="admin-created-admin@example.test",
            role="admin",
            token_hash="m" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_admin_invitation_rls_allows_employee_revoke_but_not_admin_revoke(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["admin"],
            company_id=tenant_records["company_a"],
        )
        employee_invite = db.execute(
            update(Invitation)
            .where(Invitation.id == tenant_records["invitation_a"])
            .values(revoked_at=datetime.now(timezone.utc))
        )
        assert employee_invite.rowcount == 1
        db.rollback()

    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["admin"],
            company_id=tenant_records["company_a"],
        )
        with pytest.raises(DBAPIError):
            db.execute(
                update(Invitation)
                .where(Invitation.id == tenant_records["invitation_admin"])
                .values(revoked_at=datetime.now(timezone.utc))
            )
        db.rollback()
    engine.dispose()


def test_invitation_acceptance_requires_invitee_email_to_match_database_identity(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_b"],
            company_id=tenant_records["company_a"],
        )
        db.execute(select(func.set_config("app.invited_email", "invitee-a@example.test", True)))
        with pytest.raises(DBAPIError):
            db.execute(
                update(Invitation)
                .where(Invitation.id == tenant_records["invitation_a"])
                .values(
                    accepted_at=datetime.now(timezone.utc),
                    accepted_by_user_id=tenant_records["user_b"],
                )
            )
        db.rollback()
    engine.dispose()


def test_users_are_hidden_without_context_and_resolved_by_exact_oidc_identity(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        assert db.scalars(select(User)).all() == []
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(
            select(func.set_config(
                "app.oidc_subject",
                f"user-a-{tenant_records['user_a']}",
                True,
            ))
        )
        visible = db.scalars(select(User)).all()
        assert len(visible) == 1
        assert visible[0].id == tenant_records["user_a"]
        assert db.scalar(
            select(User).where(User.id == tenant_records["user_b"])
        ) is None
        db.rollback()
    engine.dispose()


def test_user_lookup_by_target_id_requires_owner_or_admin_membership(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.execute(
            select(func.set_config(
                "app.target_user_id",
                str(tenant_records["coworker"]),
                True,
            ))
        )
        assert db.scalar(
            select(User).where(User.id == tenant_records["coworker"])
        ) is not None
        db.rollback()

    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["coworker"],
            company_id=tenant_records["company_a"],
        )
        db.execute(
            select(func.set_config(
                "app.target_user_id",
                str(tenant_records["user_a"]),
                True,
            ))
        )
        assert db.scalar(
            select(User).where(User.id == tenant_records["user_a"])
        ) is None
        db.rollback()
    engine.dispose()


def test_user_insert_requires_verified_invitation_identity_context(tenant_records):
    engine = create_engine(APP_URL)
    new_user_id = uuid.uuid4()
    with Session(engine) as db:
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(select(func.set_config("app.oidc_subject", "new-invited-user", True)))
        db.execute(select(func.set_config("app.invited_email", "new-invited@example.test", True)))
        db.add(User(
            id=new_user_id,
            issuer="https://issuer.test/",
            subject="new-invited-user",
            email="new-invited@example.test",
            status="active",
        ))
        db.commit()

    with Session(engine) as db:
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(select(func.set_config("app.oidc_subject", "wrong-email-user", True)))
        db.execute(select(func.set_config("app.invited_email", "verified@example.test", True)))
        db.add(User(
            id=uuid.uuid4(),
            issuer="https://issuer.test/",
            subject="wrong-email-user",
            email="unverified@example.test",
            status="active",
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_user_update_is_self_scoped_and_email_must_match_verified_context(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"])
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(
            select(func.set_config(
                "app.oidc_subject",
                f"user-a-{tenant_records['user_a']}",
                True,
            ))
        )
        db.execute(select(func.set_config("app.invited_email", "changed@example.test", True)))
        changed = db.execute(
            update(User)
            .where(User.id == tenant_records["user_a"])
            .values(email="changed@example.test")
        )
        assert changed.rowcount == 1
        db.commit()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"])
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(
            select(func.set_config(
                "app.oidc_subject",
                f"user-a-{tenant_records['user_a']}",
                True,
            ))
        )
        db.execute(select(func.set_config("app.invited_email", "changed@example.test", True)))
        other = db.execute(
            update(User)
            .where(User.id == tenant_records["user_b"])
            .values(email="changed@example.test")
        )
        assert other.rowcount == 0
        db.rollback()
    engine.dispose()


def test_user_account_status_is_immutable_to_runtime_role(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"])
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(
            select(func.set_config(
                "app.oidc_subject",
                f"user-a-{tenant_records['user_a']}",
                True,
            ))
        )
        db.execute(select(func.set_config("app.invited_email", "invitee-a@example.test", True)))
        with pytest.raises(DBAPIError):
            db.execute(
                update(User)
                .where(User.id == tenant_records["user_a"])
                .values(status="disabled")
            )
        db.rollback()
    engine.dispose()



def test_user_token_validity_cutoff_is_immutable_to_runtime_role(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"])
        db.execute(select(func.set_config("app.oidc_issuer", "https://issuer.test/", True)))
        db.execute(
            select(func.set_config(
                "app.oidc_subject",
                f"user-a-{tenant_records['user_a']}",
                True,
            ))
        )
        db.execute(select(func.set_config("app.invited_email", "invitee-a@example.test", True)))
        with pytest.raises(DBAPIError):
            db.execute(
                update(User)
                .where(User.id == tenant_records["user_a"])
                .values(token_valid_after=datetime.now(timezone.utc))
            )
        db.rollback()
    engine.dispose()



def test_user_delete_is_denied_to_runtime_role(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"])
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(delete(User).where(User.id == tenant_records["user_a"]))
        db.rollback()
    engine.dispose()

OPERATOR_URL = os.getenv("OPERATOR_DATABASE_URL", "").strip()


def test_operator_role_can_change_account_status_and_write_append_only_audit(tenant_records):
    assert OPERATOR_URL, "OPERATOR_DATABASE_URL must be configured for PostgreSQL operator tests."
    engine = create_engine(OPERATOR_URL)
    changed_at = datetime.now(timezone.utc)
    with engine.begin() as connection:
        role = connection.execute(
            text(
                """
                SELECT session_user, r.rolsuper, r.rolbypassrls
                FROM pg_roles AS r WHERE r.rolname = session_user
                """
            )
        ).mappings().one()
        assert role["session_user"] == "vandal_operator"
        assert role["rolsuper"] is False
        assert role["rolbypassrls"] is True

        previous = connection.execute(
            text("SELECT status FROM users WHERE id = :user_id FOR UPDATE"),
            {"user_id": tenant_records["user_a"]},
        ).scalar_one()
        assert previous == "active"
        connection.execute(
            text(
                """
                SELECT
                    set_config('app.operator_reason_code', 'security_review', true),
                    set_config('app.operator_reason', 'CI integration test', true)
                """
            )
        )
        connection.execute(
            text(
                """
                UPDATE users
                SET status = 'disabled', token_valid_after = :changed_at
                WHERE id = :user_id
                """
            ),
            {"changed_at": changed_at, "user_id": tenant_records["user_a"]},
        )

    with engine.begin() as connection:
        row = connection.execute(
            text("SELECT status FROM users WHERE id = :user_id"),
            {"user_id": tenant_records["user_a"]},
        ).mappings().one()
        assert row["status"] == "disabled"
        audit = connection.execute(
            text("SELECT action, actor_db_role FROM operator_audit_events WHERE target_user_id = :user_id"),
            {"user_id": tenant_records["user_a"]},
        ).mappings().one()
        assert audit["action"] == "account.disabled"
        assert audit["actor_db_role"] == "vandal_operator"

        with Session(create_engine(ADMIN_URL)) as admin_db:
            cutoff = admin_db.scalar(
                select(User.token_valid_after).where(User.id == tenant_records["user_a"])
            )
            assert cutoff is not None

        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(
                    text("INSERT INTO operator_audit_events (id, target_user_id, actor_db_role, action, previous_status, new_status, reason_code, reason, occurred_at) VALUES (gen_random_uuid(), :user_id, 'vandal_operator', 'account.disabled', 'active', 'disabled', 'security_review', 'forged', now())"),
                    {"user_id": tenant_records["user_a"]},
                )
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(
                    text("UPDATE operator_audit_events SET reason = 'tampered' WHERE target_user_id = :user_id"),
                    {"user_id": tenant_records["user_a"]},
                )
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(text("SELECT email FROM users WHERE id = :user_id"), {"user_id": tenant_records["user_a"]})
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(
                    text("UPDATE users SET display_name = 'operator-tamper' WHERE id = :user_id"),
                    {"user_id": tenant_records["user_a"]},
                )
        connection.rollback()
    engine.dispose()


def test_application_role_cannot_read_operator_audit_events(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        with pytest.raises(DBAPIError):
            db.execute(text("SELECT * FROM operator_audit_events")).all()
        db.rollback()
    engine.dispose()


def test_operator_status_change_without_reason_context_is_rejected(tenant_records):
    engine = create_engine(OPERATOR_URL)
    with engine.connect() as connection:
        transaction = connection.begin()
        with pytest.raises(DBAPIError):
            connection.execute(
                text(
                    """
                    UPDATE users
                    SET status = 'disabled', token_valid_after = now()
                    WHERE id = :user_id
                    """
                ),
                {"user_id": tenant_records["user_b"]},
            )
        transaction.rollback()
    engine.dispose()


def test_operator_reenable_advances_cutoff_and_records_second_event(tenant_records):
    assert OPERATOR_URL, "OPERATOR_DATABASE_URL must be configured for PostgreSQL operator tests."
    engine = create_engine(OPERATOR_URL)
    first_cutoff = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.operator_reason_code', 'security_review', true)"))
        connection.execute(text("SELECT set_config('app.operator_reason', 'disable test', true)"))
        connection.execute(
            text("UPDATE users SET status = 'disabled', token_valid_after = :cutoff WHERE id = :user_id"),
            {"cutoff": first_cutoff, "user_id": tenant_records["user_b"]},
        )
    second_cutoff = first_cutoff + timedelta(seconds=2)
    with engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.operator_reason_code', 'account_recovery', true)"))
        connection.execute(text("SELECT set_config('app.operator_reason', 'reenable test', true)"))
        connection.execute(
            text("UPDATE users SET status = 'active', token_valid_after = :cutoff WHERE id = :user_id"),
            {"cutoff": second_cutoff, "user_id": tenant_records["user_b"]},
        )
        events = connection.execute(
            text("SELECT action, previous_status, new_status FROM operator_audit_events WHERE target_user_id = :user_id ORDER BY occurred_at, action"),
            {"user_id": tenant_records["user_b"]},
        ).mappings().all()
        assert [(e["action"], e["previous_status"], e["new_status"]) for e in events] == [
            ("account.disabled", "active", "disabled"),
            ("account.enabled", "disabled", "active"),
        ]
    with Session(create_engine(ADMIN_URL)) as admin_db:
        cutoff = admin_db.execute(
            text("SELECT token_valid_after FROM users WHERE id = :user_id"),
            {"user_id": tenant_records["user_b"]},
        ).scalar_one()
        assert cutoff == second_cutoff
    engine.dispose()


def test_operator_audit_security_definer_uses_restricted_migration_owner_and_safe_search_path():
    engine = create_engine(ADMIN_URL)
    with engine.connect() as connection:
        function = connection.execute(
            text(
                """
                SELECT
                    p.prosecdef,
                    p.proconfig,
                    owner.rolname AS owner_name,
                    owner.rolsuper,
                    owner.rolbypassrls
                FROM pg_proc AS p
                JOIN pg_roles AS owner ON owner.oid = p.proowner
                WHERE p.oid = 'public.record_operator_account_change()'::regprocedure
                """
            )
        ).mappings().one()
    engine.dispose()

    assert function["prosecdef"] is True
    assert function["owner_name"] == "vandal_migrator"
    assert function["rolsuper"] is False
    assert function["rolbypassrls"] is False
    assert function["proconfig"] == ["search_path=pg_catalog"]


def test_operator_audit_is_append_only_even_for_table_owner(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    event = OperatorAuditEvent(
        id=uuid.uuid4(),
        target_user_id=tenant_records["user_a"],
        actor_db_role="test_admin",
        action="account.disabled",
        previous_status="active",
        new_status="disabled",
        reason_code="security_review",
        reason="append-only trigger test",
    )
    event_id = event.id
    with Session(admin_engine) as db:
        db.add(event)
        db.commit()
    with admin_engine.connect() as connection:
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(
                    text("UPDATE operator_audit_events SET reason = 'tampered' WHERE id = :event_id"),
                    {"event_id": event_id},
                )
        with pytest.raises(DBAPIError):
            with connection.begin_nested():
                connection.execute(
                    text("DELETE FROM operator_audit_events WHERE id = :event_id"),
                    {"event_id": event_id},
                )
    admin_engine.dispose()

def test_migration_role_is_not_a_rls_bypass_and_force_rls_applies(tenant_records):
    engine = create_engine(MIGRATION_URL)
    with engine.connect() as connection:
        privileges = connection.execute(
            text(
                """
                SELECT r.rolsuper, r.rolbypassrls, r.rolinherit,
                       EXISTS (SELECT 1 FROM pg_auth_members AS m WHERE m.member = r.oid) AS has_role_memberships
                FROM pg_roles AS r
                WHERE r.rolname = current_user
                """
            )
        ).one()
        assert privileges.rolsuper is False
        assert privileges.rolbypassrls is False
        assert privileges.rolinherit is False
        assert privileges.has_role_memberships is False
        # The migration role owns the tables, so this also proves FORCE ROW LEVEL
        # SECURITY applies to the owner connection when no transaction context exists.
        assert connection.execute(text("SELECT count(*) FROM users")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM companies")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM memberships")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM invitations")).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM audit_events")).scalar_one() == 0
    engine.dispose()

def test_bootstrap_role_is_non_superuser_and_has_only_one_time_privileges(tenant_records):
    engine = create_engine(BOOTSTRAP_URL)
    with engine.connect() as connection:
        role = connection.execute(
            text(
                """
                SELECT r.rolname, r.rolsuper, r.rolbypassrls, r.rolinherit,
                       EXISTS (SELECT 1 FROM pg_auth_members AS m WHERE m.member = r.oid) AS has_role_memberships,
                       has_column_privilege(current_user, 'users', 'id', 'SELECT') AS can_read_user_id,
                       has_column_privilege(current_user, 'users', 'email', 'SELECT') AS can_read_user_email,
                       has_table_privilege(current_user, 'users', 'INSERT') AS can_insert_users,
                       has_table_privilege(current_user, 'companies', 'INSERT') AS can_insert_companies,
                       has_table_privilege(current_user, 'memberships', 'INSERT') AS can_insert_memberships,
                       has_table_privilege(current_user, 'audit_events', 'INSERT') AS can_insert_audit,
                       has_table_privilege(current_user, 'companies', 'SELECT') AS can_read_companies,
                       has_table_privilege(current_user, 'memberships', 'SELECT') AS can_read_memberships,
                       has_table_privilege(current_user, 'audit_events', 'SELECT') AS can_read_audit,
                       has_table_privilege(current_user, 'operator_audit_events', 'SELECT') AS can_read_operator_audit,
                       has_table_privilege(current_user, 'users', 'UPDATE') AS can_update_users,
                       has_table_privilege(current_user, 'users', 'DELETE') AS can_delete_users
                FROM pg_roles AS r
                WHERE r.rolname = current_user
                """
            )
        ).mappings().one()
        assert role["rolname"] == "vandal_bootstrap"
        assert role["rolsuper"] is False
        assert role["rolbypassrls"] is True
        assert role["rolinherit"] is False
        assert role["has_role_memberships"] is False
        assert role["can_read_user_id"] is True
        assert role["can_read_user_email"] is False
        assert role["can_insert_users"] is True
        assert role["can_insert_companies"] is True
        assert role["can_insert_memberships"] is True
        assert role["can_insert_audit"] is True
        assert role["can_read_companies"] is False
        assert role["can_read_memberships"] is False
        assert role["can_read_audit"] is False
        assert role["can_read_operator_audit"] is False
        assert role["can_update_users"] is False
        assert role["can_delete_users"] is False
    engine.dispose()


OPERATOR_URL = os.getenv("OPERATOR_DATABASE_URL", "").strip()



def test_knowledge_documents_and_chunks_are_isolated_by_company_rls(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        assert db.scalars(select(KnowledgeDocument)).all() == []
        assert db.scalars(select(KnowledgeChunk)).all() == []

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        documents = db.scalars(select(KnowledgeDocument)).all()
        chunks = db.scalars(select(KnowledgeChunk)).all()
        assert [item.id for item in documents] == [tenant_records["knowledge_doc_a"]]
        assert [item.document_id for item in chunks] == [tenant_records["knowledge_doc_a"]]
        assert chunks[0].content == "Private A facts"

        distance = KnowledgeChunk.embedding.cosine_distance([0.01] * 1536)
        nearest = db.execute(
            select(KnowledgeChunk, distance.label("distance"))
            .where(KnowledgeChunk.company_id == tenant_records["company_a"])
            .order_by(distance)
            .limit(1)
        ).one()
        assert nearest[0].document_id == tenant_records["knowledge_doc_a"]
        assert nearest.distance == pytest.approx(0.0, abs=1e-5)
        db.rollback()
    engine.dispose()



def test_archived_knowledge_documents_and_chunks_are_hidden_from_employees(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
        document = db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.id == tenant_records["knowledge_doc_a"])
        )
        assert document is not None
        document.status = "archived"
        document.archived_at = datetime.now(timezone.utc)
        document.archived_by_user_id = tenant_records["user_a"]
        db.commit()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        assert db.scalars(select(KnowledgeDocument)).all() == []
        assert db.scalars(select(KnowledgeChunk)).all() == []
        db.rollback()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
        documents = db.scalars(select(KnowledgeDocument)).all()
        chunks = db.scalars(select(KnowledgeChunk)).all()
        assert [item.id for item in documents] == [tenant_records["knowledge_doc_a"]]
        assert [item.document_id for item in chunks] == [tenant_records["knowledge_doc_a"]]
        document = documents[0]
        document.status = "active"
        document.archived_at = None
        document.archived_by_user_id = None
        db.commit()
    engine.dispose()


def test_employee_cannot_update_knowledge_document_lifecycle(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        result = db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == tenant_records["knowledge_doc_a"])
            .values(
                status="archived",
                archived_at=datetime.now(timezone.utc),
                archived_by_user_id=tenant_records["coworker"],
            )
        )
        assert result.rowcount == 0
        db.rollback()
    engine.dispose()



def test_version_history_and_chunks_are_current_only_for_employees(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)
    with Session(admin_engine) as db:
        db.execute(
            text("SELECT set_config('app.user_id', :user_id, true)"),
            {"user_id": str(tenant_records["user_a"])},
        )
        db.add(
            KnowledgeDocumentVersion(
                company_id=tenant_records["company_a"],
                document_id=tenant_records["knowledge_doc_a"],
                version_number=2,
                title="Tenant A version 2",
                source_type="manual_text",
                language="en",
                content_text="Version two private content.",
                content_sha256="b" * 64,
                created_by_user_id=tenant_records["user_a"],
                change_note="Second version",
            )
        )
        db.flush()
        document = db.get(KnowledgeDocument, tenant_records["knowledge_doc_a"])
        document.current_version_number = 2
        db.flush()
        db.add(
            KnowledgeChunk(
                company_id=tenant_records["company_a"],
                document_id=tenant_records["knowledge_doc_a"],
                version_number=2,
                chunk_index=0,
                content="Version two private content.",
                language="en",
                embedding=[0.03] * 1536,
            )
        )
        db.commit()

    with Session(app_engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        visible_versions = db.scalars(
            select(KnowledgeDocumentVersion).where(
                KnowledgeDocumentVersion.document_id == tenant_records["knowledge_doc_a"]
            )
        ).all()
        visible_chunks = db.scalars(
            select(KnowledgeChunk).where(KnowledgeChunk.document_id == tenant_records["knowledge_doc_a"])
        ).all()
        assert [version.version_number for version in visible_versions] == [2]
        assert [chunk.version_number for chunk in visible_chunks] == [2]
        db.rollback()

    with Session(app_engine) as db:
        _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
        visible_versions = db.scalars(
            select(KnowledgeDocumentVersion).where(
                KnowledgeDocumentVersion.document_id == tenant_records["knowledge_doc_a"]
            ).order_by(KnowledgeDocumentVersion.version_number)
        ).all()
        visible_chunks = db.scalars(
            select(KnowledgeChunk).where(KnowledgeChunk.document_id == tenant_records["knowledge_doc_a"])
        ).all()
        assert [version.version_number for version in visible_versions] == [1, 2]
        assert sorted(chunk.version_number for chunk in visible_chunks) == [1, 2]
        with pytest.raises(DBAPIError):
            db.execute(
                update(KnowledgeDocumentVersion)
                .where(KnowledgeDocumentVersion.document_id == tenant_records["knowledge_doc_a"])
                .values(title="Tampered history")
            )
        db.rollback()

    admin_engine.dispose()
    app_engine.dispose()


def test_employee_cannot_insert_knowledge_document_version(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        db.add(
            KnowledgeDocumentVersion(
                company_id=tenant_records["company_a"],
                document_id=tenant_records["knowledge_doc_a"],
                version_number=2,
                title="Unauthorized version",
                source_type="manual_text",
                language="en",
                created_by_user_id=tenant_records["coworker"],
                change_note="should be denied",
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()

def test_uploaded_file_bytes_are_private_to_owner_and_admin(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)
    file_a = b"private tenant A fixture file"
    file_b = b"private tenant B fixture file"
    with Session(admin_engine) as db:
        db.add_all([
            KnowledgeDocumentVersion(
                company_id=tenant_records["company_a"],
                document_id=tenant_records["knowledge_doc_a"],
                version_number=2,
                title="Tenant A uploaded version",
                source_type="file_upload",
                language="en",
                content_text="Private A file text",
                content_sha256="c" * 64,
                created_by_user_id=tenant_records["user_a"],
                change_note="Upload fixture",
                original_filename="private-a.txt",
                media_type="text/plain",
                file_size_bytes=len(file_a),
                file_sha256="d" * 64,
            ),
            KnowledgeDocumentVersion(
                company_id=tenant_records["company_b"],
                document_id=tenant_records["knowledge_doc_b"],
                version_number=2,
                title="Tenant B uploaded version",
                source_type="file_upload",
                language="en",
                content_text="Private B file text",
                content_sha256="e" * 64,
                created_by_user_id=tenant_records["user_b"],
                change_note="Upload fixture",
                original_filename="private-b.txt",
                media_type="text/plain",
                file_size_bytes=len(file_b),
                file_sha256="f" * 64,
            ),
        ])
        db.flush()
        document_a = db.get(KnowledgeDocument, tenant_records["knowledge_doc_a"])
        document_b = db.get(KnowledgeDocument, tenant_records["knowledge_doc_b"])
        document_a.current_version_number = 2
        document_b.current_version_number = 2
        db.flush()
        db.add_all([
            KnowledgeDocumentFile(
                company_id=tenant_records["company_a"],
                document_id=tenant_records["knowledge_doc_a"],
                version_number=2,
                content=file_a,
            ),
            KnowledgeDocumentFile(
                company_id=tenant_records["company_b"],
                document_id=tenant_records["knowledge_doc_b"],
                version_number=2,
                content=file_b,
            ),
        ])
        db.commit()

    # An employee in tenant A cannot see file bytes.
    with Session(app_engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        assert db.scalars(select(KnowledgeDocumentFile)).all() == []
        db.rollback()

    # Owner and Admin can read tenant A files, but neither can cross into tenant B.
    for actor_id in (tenant_records["user_a"], tenant_records["admin"]):
        with Session(app_engine) as db:
            _set_context(db, user_id=actor_id, company_id=tenant_records["company_a"])
            files = db.scalars(select(KnowledgeDocumentFile)).all()
            assert len(files) == 1
            assert files[0].content == file_a
            assert db.scalars(
                select(KnowledgeDocumentFile).where(
                    KnowledgeDocumentFile.company_id == tenant_records["company_b"]
                )
            ).all() == []
            with pytest.raises(DBAPIError):
                db.execute(
                    update(KnowledgeDocumentFile)
                    .where(KnowledgeDocumentFile.document_id == tenant_records["knowledge_doc_a"])
                    .values(content=b"tampered")
                )
            db.rollback()

    # Tenant B's owner can see only tenant B's original file.
    with Session(app_engine) as db:
        _set_context(db, user_id=tenant_records["user_b"], company_id=tenant_records["company_b"])
        files = db.scalars(select(KnowledgeDocumentFile)).all()
        assert len(files) == 1
        assert files[0].content == file_b
        assert db.scalars(
            select(KnowledgeDocumentFile).where(
                KnowledgeDocumentFile.company_id == tenant_records["company_a"]
            )
        ).all() == []
        db.rollback()

    admin_engine.dispose()
    app_engine.dispose()


def test_knowledge_document_insert_requires_admin_membership_and_selected_tenant(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_b"],
        )
        db.add(
            KnowledgeDocument(
                id=uuid.uuid4(),
                company_id=tenant_records["company_b"],
                created_by_user_id=tenant_records["user_a"],
                title="Cross-tenant attempt",
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_conversation_history_is_scoped_by_tenant_and_employee_creator(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)
    now = datetime.now(timezone.utc)
    owner_thread = uuid.uuid4()
    employee_thread = uuid.uuid4()
    foreign_thread = uuid.uuid4()
    expired_thread = uuid.uuid4()
    with Session(admin_engine) as db:
        db.add_all([
            ConversationThread(
                id=owner_thread, company_id=tenant_records["company_a"],
                created_by_user_id=tenant_records["user_a"], title="Owner conversation",
                created_at=now, expires_at=now + timedelta(days=30),
            ),
            ConversationThread(
                id=employee_thread, company_id=tenant_records["company_a"],
                created_by_user_id=tenant_records["coworker"], title="Employee conversation",
                created_at=now, expires_at=now + timedelta(days=30),
            ),
            ConversationThread(
                id=foreign_thread, company_id=tenant_records["company_b"],
                created_by_user_id=tenant_records["user_b"], title="Foreign conversation",
                created_at=now, expires_at=now + timedelta(days=30),
            ),
            ConversationThread(
                id=expired_thread, company_id=tenant_records["company_a"],
                created_by_user_id=tenant_records["user_a"], title="Expired conversation",
                created_at=now - timedelta(days=31), expires_at=now - timedelta(days=1),
            ),
        ])
        db.flush()
        db.add_all([
            ConversationMessage(
                company_id=tenant_records["company_a"], thread_id=owner_thread,
                actor_user_id=tenant_records["user_a"], sender_type="customer",
                sequence_number=1, content="Private owner conversation",
            ),
            ConversationMessage(
                company_id=tenant_records["company_a"], thread_id=employee_thread,
                actor_user_id=tenant_records["coworker"], sender_type="customer",
                sequence_number=1, content="Private employee conversation",
            ),
            ConversationMessage(
                company_id=tenant_records["company_b"], thread_id=foreign_thread,
                actor_user_id=tenant_records["user_b"], sender_type="customer",
                sequence_number=1, content="Private tenant B conversation",
            ),
        ])
        db.commit()

    try:
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            visible = db.scalars(select(ConversationThread).order_by(ConversationThread.id)).all()
            assert {item.id for item in visible} == {owner_thread, employee_thread}
            assert expired_thread not in {item.id for item in visible}
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
            visible = db.scalars(select(ConversationThread)).all()
            assert [item.id for item in visible] == [employee_thread]
            messages = db.scalars(select(ConversationMessage)).all()
            assert [item.content for item in messages] == ["Private employee conversation"]
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["admin"], company_id=tenant_records["company_a"])
            visible = db.scalars(select(ConversationThread)).all()
            assert {item.id for item in visible} == {owner_thread, employee_thread}
            assert expired_thread not in {item.id for item in visible}
            assert db.scalars(
                select(ConversationThread).where(ConversationThread.company_id == tenant_records["company_b"])
            ).all() == []
            with pytest.raises(DBAPIError):
                db.execute(
                    update(ConversationMessage)
                    .where(ConversationMessage.thread_id == owner_thread)
                    .values(content="tampered")
                )
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_b"], company_id=tenant_records["company_b"])
            visible = db.scalars(select(ConversationThread)).all()
            assert [item.id for item in visible] == [foreign_thread]
            db.rollback()

        # Deactivating a membership immediately removes direct RLS visibility,
        # even if a stale caller supplies the previous company context.
        with Session(admin_engine) as db:
            db.execute(
                update(Membership)
                .where(
                    Membership.user_id == tenant_records["coworker"],
                    Membership.company_id == tenant_records["company_a"],
                )
                .values(is_active=False)
            )
            db.commit()
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
            assert db.scalars(select(ConversationThread)).all() == []
            db.rollback()

        # The database policy rejects a caller that tries to retain a thread
        # beyond the one-year maximum even if it bypasses the application API.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            db.add(
                ConversationThread(
                    id=uuid.uuid4(), company_id=tenant_records["company_a"],
                    created_by_user_id=tenant_records["user_a"], title="Over-retention attempt",
                    created_at=now, expires_at=now + timedelta(days=366),
                )
            )
            with pytest.raises(DBAPIError):
                db.flush()
            db.rollback()
    finally:
        with Session(admin_engine) as db:
            db.execute(
                ConversationMessage.__table__.delete().where(
                    ConversationMessage.thread_id.in_([owner_thread, employee_thread, foreign_thread, expired_thread])
                )
            )
            db.execute(
                ConversationThread.__table__.delete().where(
                    ConversationThread.id.in_([owner_thread, employee_thread, foreign_thread, expired_thread])
                )
            )
            db.commit()
        admin_engine.dispose()
        app_engine.dispose()


def test_business_memory_is_reviewed_tenant_scoped_and_creator_scoped(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)
    now = datetime.now(timezone.utc)
    owner_thread = uuid.uuid4()
    employee_thread = uuid.uuid4()
    foreign_thread = uuid.uuid4()
    owner_message_id = uuid.uuid4()
    employee_message_id = uuid.uuid4()
    foreign_message_id = uuid.uuid4()
    with Session(admin_engine) as db:
        db.add_all([
            ConversationThread(
                id=owner_thread, company_id=tenant_records["company_a"],
                created_by_user_id=tenant_records["user_a"], title="Owner memory source",
                created_at=now, expires_at=now + timedelta(days=30),
            ),
            ConversationThread(
                id=employee_thread, company_id=tenant_records["company_a"],
                created_by_user_id=tenant_records["coworker"], title="Employee memory source",
                created_at=now, expires_at=now + timedelta(days=30),
            ),
            ConversationThread(
                id=foreign_thread, company_id=tenant_records["company_b"],
                created_by_user_id=tenant_records["user_b"], title="Tenant B memory source",
                created_at=now, expires_at=now + timedelta(days=30),
            ),
        ])
        db.flush()
        db.add_all([
            ConversationMessage(
                id=owner_message_id, company_id=tenant_records["company_a"], thread_id=owner_thread,
                actor_user_id=tenant_records["user_a"], sender_type="customer",
                sequence_number=1, content="Owner source message",
            ),
            ConversationMessage(
                id=employee_message_id, company_id=tenant_records["company_a"], thread_id=employee_thread,
                actor_user_id=tenant_records["coworker"], sender_type="customer",
                sequence_number=1, content="Employee source message",
            ),
            ConversationMessage(
                id=foreign_message_id, company_id=tenant_records["company_b"], thread_id=foreign_thread,
                actor_user_id=tenant_records["user_b"], sender_type="customer",
                sequence_number=1, content="Tenant B source message",
            ),
        ])
        db.flush()
        db.add_all([
            ConversationSummary(
                company_id=tenant_records["company_a"], conversation_id=owner_thread,
                summary_text="Pending owner summary.", source_message_ids=[str(owner_message_id)],
                source_through_sequence=1, status="pending_review",
                created_by_user_id=tenant_records["user_a"], created_at=now,
                expires_at=now + timedelta(days=30),
            ),
            ConversationSummary(
                company_id=tenant_records["company_a"], conversation_id=employee_thread,
                summary_text="Approved employee summary.", source_message_ids=[str(employee_message_id)],
                source_through_sequence=1, status="approved",
                created_by_user_id=tenant_records["coworker"], reviewed_by_user_id=tenant_records["admin"],
                reviewed_at=now, created_at=now, expires_at=now + timedelta(days=30),
            ),
            ConversationSummary(
                company_id=tenant_records["company_b"], conversation_id=foreign_thread,
                summary_text="Tenant B summary.", source_message_ids=[str(foreign_message_id)],
                source_through_sequence=1, status="approved",
                created_by_user_id=tenant_records["user_b"], reviewed_by_user_id=tenant_records["user_b"],
                reviewed_at=now, created_at=now, expires_at=now + timedelta(days=30),
            ),
            BusinessMemoryFact(
                company_id=tenant_records["company_a"], fact_text="Pending fact A.",
                category="service", scope="company", status="pending_review",
                source_type="manual", source_message_ids=[], confidence=0.8,
                created_by_user_id=tenant_records["user_a"], valid_from=now,
                created_at=now, expires_at=now + timedelta(days=30),
            ),
            BusinessMemoryFact(
                company_id=tenant_records["company_a"], fact_text="Approved fact A.",
                category="service", scope="company", status="approved",
                source_type="manual", source_message_ids=[], confidence=0.8,
                created_by_user_id=tenant_records["user_a"], reviewed_by_user_id=tenant_records["admin"],
                reviewed_at=now, valid_from=now, created_at=now, expires_at=now + timedelta(days=30),
            ),
            BusinessMemoryFact(
                company_id=tenant_records["company_b"], fact_text="Approved fact B.",
                category="service", scope="company", status="approved",
                source_type="manual", source_message_ids=[], confidence=0.8,
                created_by_user_id=tenant_records["user_b"], reviewed_by_user_id=tenant_records["user_b"],
                reviewed_at=now, valid_from=now, created_at=now, expires_at=now + timedelta(days=30),
            ),
        ])
        db.commit()

    try:
        # The runtime role cannot bypass the checked SECURITY DEFINER deletion API.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            with pytest.raises(DBAPIError):
                db.execute(
                    delete(ConversationThread).where(ConversationThread.id == owner_thread)
                )
            db.rollback()

        # A caller cannot attach a message from another thread as provenance.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            db.add(
                BusinessMemoryFact(
                    company_id=tenant_records["company_a"], fact_text="Forged provenance.",
                    category="service", scope="company", status="pending_review",
                    source_type="conversation", source_conversation_id=owner_thread,
                    source_message_ids=[str(employee_message_id)], confidence=0.8,
                    created_by_user_id=tenant_records["user_a"], valid_from=now,
                    created_at=now, expires_at=now + timedelta(days=30),
                )
            )
            with pytest.raises(DBAPIError):
                db.flush()
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            summaries = db.scalars(select(ConversationSummary)).all()
            facts = db.scalars(select(BusinessMemoryFact)).all()
            assert len(summaries) == 2
            assert {item.fact_text for item in facts} == {"Pending fact A.", "Approved fact A."}
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
            summaries = db.scalars(select(ConversationSummary)).all()
            facts = db.scalars(select(BusinessMemoryFact)).all()
            assert [item.summary_text for item in summaries] == ["Approved employee summary."]
            assert [item.fact_text for item in facts] == ["Approved fact A."]
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_b"], company_id=tenant_records["company_b"])
            summaries = db.scalars(select(ConversationSummary)).all()
            facts = db.scalars(select(BusinessMemoryFact)).all()
            assert [item.summary_text for item in summaries] == ["Tenant B summary."]
            assert [item.fact_text for item in facts] == ["Approved fact B."]
            db.rollback()

        # Owner can approve a pending fact, but the fact content/provenance
        # itself remains immutable at the database privilege and trigger layers.
        pending_fact_id = None
        with Session(admin_engine) as db:
            pending = db.scalar(
                select(BusinessMemoryFact).where(
                    BusinessMemoryFact.company_id == tenant_records["company_a"],
                    BusinessMemoryFact.status == "pending_review",
                )
            )
            pending_fact_id = pending.id
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            pending = db.scalar(select(BusinessMemoryFact).where(BusinessMemoryFact.id == pending_fact_id))
            pending.status = "approved"
            pending.reviewed_by_user_id = tenant_records["user_a"]
            pending.reviewed_at = now
            db.commit()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            with pytest.raises(DBAPIError):
                db.execute(
                    update(BusinessMemoryFact)
                    .where(BusinessMemoryFact.id == pending_fact_id)
                    .values(fact_text="silently changed")
                )
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
            result = db.execute(
                update(BusinessMemoryFact)
                .where(BusinessMemoryFact.id == pending_fact_id)
                .values(status="rejected", reviewed_by_user_id=tenant_records["coworker"], reviewed_at=now)
            )
            assert result.rowcount == 0
            db.rollback()
    finally:
        with Session(admin_engine) as db:
            db.execute(BusinessMemoryFact.__table__.delete().where(BusinessMemoryFact.company_id.in_([tenant_records["company_a"], tenant_records["company_b"]])))
            db.execute(ConversationSummary.__table__.delete().where(ConversationSummary.company_id.in_([tenant_records["company_a"], tenant_records["company_b"]])))
            db.execute(ConversationMessage.__table__.delete().where(ConversationMessage.thread_id.in_([owner_thread, employee_thread, foreign_thread])))
            db.execute(ConversationThread.__table__.delete().where(ConversationThread.id.in_([owner_thread, employee_thread, foreign_thread])))
            db.commit()
        admin_engine.dispose()
        app_engine.dispose()


def test_conversation_retention_functions_use_restricted_migration_owner_and_safe_search_path():
    engine = create_engine(ADMIN_URL)
    with engine.connect() as connection:
        functions = connection.execute(
            text(
                """
                SELECT
                    p.proname,
                    p.prosecdef,
                    p.proconfig,
                    owner.rolname AS owner_name,
                    owner.rolsuper,
                    owner.rolbypassrls,
                    has_function_privilege('vandal_app', p.oid, 'EXECUTE') AS app_can_execute,
                    EXISTS (
                        SELECT 1
                        FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS acl
                        WHERE acl.grantee = 0 AND acl.privilege_type = 'EXECUTE'
                    ) AS public_can_execute
                FROM pg_proc AS p
                JOIN pg_roles AS owner ON owner.oid = p.proowner
                WHERE p.oid IN (
                    'public.delete_conversation(uuid, uuid)'::regprocedure,
                    'public.purge_expired_conversations(uuid, integer)'::regprocedure
                )
                ORDER BY p.proname
                """
            )
        ).mappings().all()
    engine.dispose()

    assert {item["proname"] for item in functions} == {
        "delete_conversation",
        "purge_expired_conversations",
    }
    for function in functions:
        assert function["prosecdef"] is True
        assert function["owner_name"] == "vandal_migrator"
        assert function["rolsuper"] is False
        assert function["rolbypassrls"] is False
        assert function["proconfig"] == ["search_path=pg_catalog"]
        assert function["app_can_execute"] is True
        assert function["public_can_execute"] is False



def test_archived_knowledge_document_requires_complete_archive_metadata(tenant_records):
    engine = create_engine(ADMIN_URL)
    with Session(engine) as db:
        db.add(
            KnowledgeDocument(
                company_id=tenant_records["company_a"],
                created_by_user_id=tenant_records["user_a"],
                title="Invalid archived document",
                source_type="manual_text",
                status="archived",
                archived_at=None,
                archived_by_user_id=None,
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_decision_runs_are_tenant_isolated_and_employee_creator_scoped(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)
    now = datetime.now(timezone.utc)
    run_a = uuid.uuid4()
    run_a_employee = uuid.uuid4()
    run_b = uuid.uuid4()
    run_new = uuid.uuid4()
    run_foreign = uuid.uuid4()

    def make_run(run_id, company_id, creator_id):
        return DecisionRun(
            id=run_id,
            company_id=company_id,
            created_by_user_id=creator_id,
            task_type="other",
            confidence=0.5,
            procedure_code="manual_triage",
            plan_data={"steps": []},
            quality_data={"algorithm_version": "0.1.0", "passed": True, "checks": {}, "issues": [], "warnings": []},
            status="pending_review",
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(days=10),
        )

    try:
        with Session(admin_engine) as db:
            db.add_all([
                make_run(run_a, tenant_records["company_a"], tenant_records["user_a"]),
                make_run(run_a_employee, tenant_records["company_a"], tenant_records["coworker"]),
                make_run(run_b, tenant_records["company_b"], tenant_records["user_b"]),
            ])
            db.commit()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            visible = {item.id for item in db.scalars(select(DecisionRun)).all()}
            assert visible == {run_a, run_a_employee}
            db.rollback()

        # The authenticated application role may create and review a run only
        # inside its selected tenant and only as an owner/admin reviewer.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            db.add(make_run(run_new, tenant_records["company_a"], tenant_records["user_a"]))
            db.commit()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            reviewed = db.scalar(select(DecisionRun).where(DecisionRun.id == run_new))
            assert reviewed is not None
            reviewed.status = "approved"
            reviewed.operator_decision = "Verified by company owner."
            reviewed.reviewed_by_user_id = tenant_records["user_a"]
            reviewed.reviewed_at = datetime.now(timezone.utc)
            reviewed.updated_at = datetime.now(timezone.utc)
            db.commit()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
            visible = {item.id for item in db.scalars(select(DecisionRun)).all()}
            assert visible == {run_a_employee}
            db.rollback()

        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            db.add(make_run(run_foreign, tenant_records["company_b"], tenant_records["user_a"]))
            with pytest.raises(DBAPIError):
                db.flush()
            db.rollback()
    finally:
        with Session(admin_engine) as db:
            db.execute(delete(DecisionRun).where(DecisionRun.id.in_([run_a, run_a_employee, run_b, run_new, run_foreign])))
            db.commit()
        admin_engine.dispose()
        app_engine.dispose()



def test_vandal_connect_credentials_and_oauth_transactions_are_rls_protected(tenant_records):
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)
    now = datetime.now(timezone.utc)
    connection_a_id = uuid.uuid4()
    connection_b_id = uuid.uuid4()
    transaction_id = uuid.uuid4()
    state_hash = "f" * 64
    with Session(admin_engine) as db:
        db.add_all([
            IntegrationConnection(
                id=connection_a_id, company_id=tenant_records["company_a"], provider="google",
                provider_account_id="google-account-a", display_name="a@example.test",
                granted_scopes=["gmail.readonly"], status="connected",
                authorized_by_user_id=tenant_records["user_a"], created_at=now, updated_at=now,
            ),
            IntegrationConnection(
                id=connection_b_id, company_id=tenant_records["company_b"], provider="microsoft",
                provider_account_id="microsoft-account-b", display_name="b@example.test",
                granted_scopes=["Mail.Read"], status="connected",
                authorized_by_user_id=tenant_records["user_b"], created_at=now, updated_at=now,
            ),
        ])
        db.flush()
        db.add_all([
            IntegrationCredential(
                connection_id=connection_a_id, company_id=tenant_records["company_a"],
                encrypted_access_token=b"ciphertext-a", encrypted_refresh_token=b"refresh-ciphertext-a",
                token_expires_at=now + timedelta(hours=1), key_version="v1", updated_at=now,
            ),
            IntegrationCredential(
                connection_id=connection_b_id, company_id=tenant_records["company_b"],
                encrypted_access_token=b"ciphertext-b", encrypted_refresh_token=b"refresh-ciphertext-b",
                token_expires_at=now + timedelta(hours=1), key_version="v1", updated_at=now,
            ),
            IntegrationOAuthTransaction(
                id=transaction_id, state_hash=state_hash,
                company_id=tenant_records["company_a"], user_id=tenant_records["user_a"],
                provider="google", encrypted_code_verifier=b"encrypted-verifier",
                redirect_uri="https://vandal.example/api/integrations/google/callback",
                created_at=now, expires_at=now + timedelta(minutes=10),
            ),
        ])
        db.commit()

    try:
        # Owner can read only their own company's encrypted credential row.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
            credentials = db.scalars(select(IntegrationCredential)).all()
            assert [item.connection_id for item in credentials] == [connection_a_id]
            visible_connections = db.scalars(select(IntegrationConnection)).all()
            assert [item.id for item in visible_connections] == [connection_a_id]
            db.rollback()

        # Employee can see the connection status but cannot read credential rows.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
            assert db.scalars(select(IntegrationConnection)).all()[0].id == connection_a_id
            assert db.scalars(select(IntegrationCredential)).all() == []
            db.rollback()

        # Another tenant cannot read either connection or credentials.
        with Session(app_engine) as db:
            _set_context(db, user_id=tenant_records["user_b"], company_id=tenant_records["company_b"])
            credentials = db.scalars(select(IntegrationCredential)).all()
            assert [item.connection_id for item in credentials] == [connection_b_id]
            assert db.scalars(
                select(IntegrationCredential).where(IntegrationCredential.connection_id == connection_a_id)
            ).all() == []
            db.rollback()

        # The OAuth callback can claim only the exact, unconsumed state hash.
        with Session(app_engine) as db:
            assert db.scalars(select(IntegrationOAuthTransaction)).all() == []
            db.execute(select(func.set_config("app.integration_oauth_state_hash", state_hash, True)))
            transaction = db.scalar(
                select(IntegrationOAuthTransaction).where(
                    IntegrationOAuthTransaction.id == transaction_id
                )
            )
            assert transaction is not None
            db.rollback()

        # The app role cannot rewrite the state hash itself.
        with Session(app_engine) as db:
            db.execute(select(func.set_config("app.integration_oauth_state_hash", state_hash, True)))
            with pytest.raises(DBAPIError):
                db.execute(
                    update(IntegrationOAuthTransaction)
                    .where(IntegrationOAuthTransaction.id == transaction_id)
                    .values(state_hash="e" * 64)
                )
            db.rollback()

        # It can consume the exact selected state once, but cannot replay it.
        with Session(app_engine) as db:
            db.execute(select(func.set_config("app.integration_oauth_state_hash", state_hash, True)))
            configured_state = db.scalar(
                select(func.current_setting("app.integration_oauth_state_hash", True))
            )
            assert configured_state == state_hash
            policy_check = db.scalar(
                text("""
                    SELECT with_check FROM pg_policies
                    WHERE schemaname = 'public'
                      AND tablename = 'integration_oauth_transactions'
                      AND policyname = 'integration_oauth_transactions_update_callback'
                """)
            )
            assert policy_check and "consumed_at IS NOT NULL" in policy_check
            transaction = db.scalar(
                select(IntegrationOAuthTransaction).where(
                    IntegrationOAuthTransaction.id == transaction_id
                )
            )
            assert transaction is not None and transaction.consumed_at is None
            transaction.consumed_at = datetime.now(timezone.utc)
            db.commit()

        with Session(app_engine) as db:
            db.execute(select(func.set_config("app.integration_oauth_state_hash", state_hash, True)))
            assert db.scalars(
                select(IntegrationOAuthTransaction).where(
                    IntegrationOAuthTransaction.consumed_at.is_(None)
                )
            ).all() == []
            db.rollback()
    finally:
        with Session(admin_engine) as db:
            db.execute(IntegrationCredential.__table__.delete().where(
                IntegrationCredential.connection_id.in_([connection_a_id, connection_b_id])
            ))
            db.execute(IntegrationOAuthTransaction.__table__.delete().where(
                IntegrationOAuthTransaction.id == transaction_id
            ))
            db.execute(IntegrationConnection.__table__.delete().where(
                IntegrationConnection.id.in_([connection_a_id, connection_b_id])
            ))
            db.commit()
        admin_engine.dispose()
        app_engine.dispose()


def test_pi_invitation_rows_are_visible_only_to_managers_or_the_exact_pi_identity(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        assert db.scalars(select(PiInvitation)).all() == []
        db.rollback()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["user_a"], company_id=tenant_records["company_a"])
        visible = {item.id for item in db.scalars(select(PiInvitation)).all()}
        assert visible == {
            tenant_records["pi_invitation_a"],
            tenant_records["pi_invitation_admin"],
        }
        db.rollback()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["pi_user_a"])
        db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
        db.execute(select(func.set_config("app.oidc_subject", tenant_records["pi_uid_a"], True)))
        visible = {item.id for item in db.scalars(select(PiInvitation)).all()}
        assert visible == {tenant_records["pi_invitation_a"]}
        db.rollback()
    engine.dispose()


def test_pi_invitation_insert_requires_owner_or_admin_and_selected_company(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        db.add(PiInvitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["coworker"],
            pi_uid="employee-must-not-invite",
            role="employee",
            token_hash="1" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["admin"], company_id=tenant_records["company_a"])
        db.add(PiInvitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["admin"],
            pi_uid="admin-can-invite-employee",
            role="employee",
            token_hash="2" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        db.commit()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["admin"], company_id=tenant_records["company_a"])
        db.add(PiInvitation(
            company_id=tenant_records["company_a"],
            invited_by_user_id=tenant_records["admin"],
            pi_uid="admin-cannot-invite-admin",
            role="admin",
            token_hash="3" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        ))
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_pi_invitation_acceptance_update_requires_exact_pi_identity_and_is_terminal(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["pi_user_b"], company_id=tenant_records["company_a"])
        db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
        db.execute(select(func.set_config("app.oidc_subject", tenant_records["pi_uid_b"], True)))
        wrong_identity = db.execute(
            update(PiInvitation)
            .where(PiInvitation.id == tenant_records["pi_invitation_a"])
            .values(accepted_at=datetime.now(timezone.utc), accepted_by_user_id=tenant_records["pi_user_b"])
        )
        assert wrong_identity.rowcount == 0
        db.rollback()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["pi_user_a"], company_id=tenant_records["company_a"])
        db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
        db.execute(select(func.set_config("app.oidc_subject", tenant_records["pi_uid_a"], True)))
        accepted = db.execute(
            update(PiInvitation)
            .where(PiInvitation.id == tenant_records["pi_invitation_a"])
            .values(accepted_at=datetime.now(timezone.utc), accepted_by_user_id=tenant_records["pi_user_a"])
        )
        assert accepted.rowcount == 1
        db.commit()

    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["pi_user_a"], company_id=tenant_records["company_a"])
        db.execute(select(func.set_config("app.oidc_issuer", PI_SESSION_ISSUER, True)))
        db.execute(select(func.set_config("app.oidc_subject", tenant_records["pi_uid_a"], True)))
        replay = db.execute(
            update(PiInvitation)
            .where(PiInvitation.id == tenant_records["pi_invitation_a"])
            .values(accepted_at=None, accepted_by_user_id=None)
        )
        assert replay.rowcount == 0
        db.rollback()
    engine.dispose()


def test_employee_cannot_revoke_pi_invitation_at_database_layer(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(db, user_id=tenant_records["coworker"], company_id=tenant_records["company_a"])
        result = db.execute(
            update(PiInvitation)
            .where(PiInvitation.id == tenant_records["pi_invitation_a"])
            .values(revoked_at=datetime.now(timezone.utc))
        )
        assert result.rowcount == 0
        db.rollback()
    engine.dispose()
