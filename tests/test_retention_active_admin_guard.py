"""Integration tests for the scheduled retention worker's tenant guard.

These tests invoke the global worker, so they are deliberately opt-in and
refuse to run unless connected to a database explicitly named as synthetic/test.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db.models import BusinessMemoryFact, Company, ConversationMessage, ConversationThread, Membership, User


ADMIN_URL = os.getenv("PG_ADMIN_URL", "").strip()
RETENTION_URL = os.getenv("RETENTION_DATABASE_URL", "").strip()
ALLOW_SYNTHETIC_RUN = os.getenv("ALLOW_SYNTHETIC_RETENTION_TESTS", "").lower() == "true"

pytestmark = pytest.mark.skipif(
    not ADMIN_URL or not RETENTION_URL or not ALLOW_SYNTHETIC_RUN,
    reason="Requires explicit opt-in and dedicated synthetic PostgreSQL URLs.",
)


def test_worker_only_processes_expired_data_for_company_with_active_admin_identity():
    admin_engine = create_engine(ADMIN_URL)
    worker_engine = create_engine(RETENTION_URL)
    eligible_company_id, eligible_actor_id, expired_thread_id, live_thread_id = (
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    )
    guarded_company_id, disabled_actor_id, guarded_thread_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    fact_guard_company_id, fact_guard_actor_id = uuid.uuid4(), uuid.uuid4()
    expired_fact_id, live_child_fact_id = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)

    try:
        with admin_engine.connect() as db:
            database_name = db.execute(text("SELECT current_database()")).scalar_one()
            normalized_name = database_name.lower()
            assert "test" in normalized_name or "synthetic" in normalized_name, (
                "Refusing global retention execution outside a database named test/synthetic."
            )
            attestation = db.execute(text(
                "SELECT shobj_description(oid, 'pg_database') "
                "FROM pg_database WHERE datname = current_database()"
            )).scalar_one_or_none()
            assert attestation == "VANDAL_SYNTHETIC_RETENTION_TEST_V1", (
                "Refusing global retention execution without the explicit synthetic-only database marker."
            )

        with Session(admin_engine) as db:
            db.add_all([
                Company(id=eligible_company_id, company_name="Synthetic eligible tenant", industry="Test"),
                User(id=eligible_actor_id, issuer="https://retention-synthetic.test/", subject=str(eligible_actor_id), status="active"),
                Company(id=guarded_company_id, company_name="Synthetic guarded tenant", industry="Test"),
                User(id=disabled_actor_id, issuer="https://retention-synthetic.test/", subject=str(disabled_actor_id), status="disabled"),
                Company(id=fact_guard_company_id, company_name="Synthetic dependency-guard tenant", industry="Test"),
                User(id=fact_guard_actor_id, issuer="https://retention-synthetic.test/", subject=str(fact_guard_actor_id), status="active"),
            ])
            db.flush()
            db.add_all([
                Membership(user_id=eligible_actor_id, company_id=eligible_company_id, role="owner", is_active=True),
                Membership(user_id=disabled_actor_id, company_id=guarded_company_id, role="owner", is_active=True),
                Membership(user_id=fact_guard_actor_id, company_id=fact_guard_company_id, role="owner", is_active=True),
                ConversationThread(
                    id=expired_thread_id, company_id=eligible_company_id,
                    created_by_user_id=eligible_actor_id, title="Expired synthetic thread",
                    created_at=now - timedelta(days=3), expires_at=now - timedelta(days=1),
                ),
                ConversationThread(
                    id=live_thread_id, company_id=eligible_company_id,
                    created_by_user_id=eligible_actor_id, title="Live synthetic thread",
                    created_at=now - timedelta(hours=1), expires_at=now + timedelta(days=30),
                ),
                ConversationThread(
                    id=guarded_thread_id, company_id=guarded_company_id,
                    created_by_user_id=disabled_actor_id, title="Guarded synthetic thread",
                    created_at=now - timedelta(days=3), expires_at=now - timedelta(days=1),
                ),
            ])
            db.flush()
            db.add(BusinessMemoryFact(id=expired_fact_id, company_id=fact_guard_company_id, fact_text='Expired synthetic parent fact', category='other', scope='company', status='approved', source_type='manual', created_by_user_id=fact_guard_actor_id, created_at=now - timedelta(days=3), expires_at=now - timedelta(days=1)))
            db.flush()
            db.add(BusinessMemoryFact(id=live_child_fact_id, company_id=fact_guard_company_id, fact_text='Still-valid synthetic superseding fact', category='other', scope='company', status='approved', source_type='manual', created_by_user_id=fact_guard_actor_id, supersedes_fact_id=expired_fact_id, created_at=now - timedelta(hours=1), expires_at=now + timedelta(days=30)))
            db.flush()
            db.add_all([
                ConversationMessage(
                    company_id=eligible_company_id, thread_id=expired_thread_id,
                    actor_user_id=eligible_actor_id, sender_type="customer",
                    sequence_number=1, content="Synthetic expired message",
                    created_at=now - timedelta(days=3),
                ),
                ConversationMessage(
                    company_id=eligible_company_id, thread_id=live_thread_id,
                    actor_user_id=eligible_actor_id, sender_type="customer",
                    sequence_number=1, content="Synthetic live message",
                    created_at=now - timedelta(hours=1),
                ),
                ConversationMessage(
                    company_id=guarded_company_id, thread_id=guarded_thread_id,
                    actor_user_id=disabled_actor_id, sender_type="customer",
                    sequence_number=1, content="Synthetic protected message",
                    created_at=now - timedelta(days=3),
                ),
            ])
            db.commit()

        with worker_engine.connect() as db:
            assert db.execute(text("SELECT session_user")).scalar_one() == "vandal_retention_worker"
            secdef, function_owner = db.execute(text(
                "SELECT p.prosecdef, r.rolname FROM pg_proc p "
                "JOIN pg_roles r ON r.oid = p.proowner "
                "WHERE p.oid = 'public.run_scheduled_conversation_retention(integer)'::regprocedure"
            )).one()
            assert secdef is True
            assert function_owner == "vandal_migrator"
            role_flags = db.execute(text(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
                "FROM pg_roles WHERE rolname = session_user"
            )).one()
            assert tuple(role_flags) == (False, False, False, False)
            assert db.execute(text(
                "SELECT count(*) FROM pg_auth_members "
                "WHERE member = (SELECT oid FROM pg_roles WHERE rolname = session_user)"
            )).scalar_one() == 0
            assert db.execute(text(
                "SELECT has_function_privilege(session_user, "
                "'public.run_scheduled_conversation_retention(integer)', 'EXECUTE')"
            )).scalar_one() is True
            for helper in (
                "public.delete_conversation(uuid, uuid)",
                "public.purge_expired_conversations(uuid, integer)",
            ):
                assert db.execute(
                    text("SELECT has_function_privilege(session_user, :function_name, 'EXECUTE')"),
                    {"function_name": helper},
                ).scalar_one() is False
            for table, privilege in (
                ("public.memberships", "SELECT"),
                ("public.memberships", "INSERT"),
                ("public.memberships", "UPDATE"),
                ("public.memberships", "DELETE"),
                ("public.conversation_threads", "SELECT"),
                ("public.conversation_threads", "INSERT"),
                ("public.conversation_threads", "UPDATE"),
                ("public.conversation_threads", "DELETE"),
                ("public.conversation_messages", "SELECT"),
                ("public.conversation_messages", "INSERT"),
                ("public.conversation_messages", "UPDATE"),
                ("public.conversation_messages", "DELETE"),
                ("public.retention_worker_audit", "SELECT"),
                ("public.retention_worker_audit", "INSERT"),
            ):
                assert db.execute(
                    text("SELECT has_table_privilege(session_user, :table_name, :privilege)"),
                    {"table_name": table, "privilege": privilege},
                ).scalar_one() is False

            result = db.execute(
                text("SELECT public.run_scheduled_conversation_retention(50)")
            ).scalar_one()
            db.commit()

        assert result["threads_deleted"] >= 1
        assert result["messages_deleted"] >= 1
        assert result["companies_without_active_owner_or_admin"] >= 1
        assert result["companies_skipped_dependency_guard"] >= 1

        with admin_engine.connect() as db:
            assert db.execute(
                text("SELECT count(*) FROM conversation_threads WHERE id = :id"),
                {"id": expired_thread_id},
            ).scalar_one() == 0
            assert db.execute(
                text("SELECT count(*) FROM conversation_messages WHERE thread_id = :id"),
                {"id": expired_thread_id},
            ).scalar_one() == 0
            for protected_id in (live_thread_id, guarded_thread_id):
                assert db.execute(
                    text("SELECT count(*) FROM conversation_threads WHERE id = :id"),
                    {"id": protected_id},
                ).scalar_one() == 1
            assert db.execute(
                text("SELECT count(*) FROM conversation_messages WHERE thread_id = :id"),
                {"id": live_thread_id},
            ).scalar_one() == 1
            assert db.execute(
                text("SELECT count(*) FROM conversation_messages WHERE thread_id = :id"),
                {"id": guarded_thread_id},
            ).scalar_one() == 1
            assert db.execute(
                text("SELECT count(*) FROM business_memory_facts WHERE id IN (:parent, :child)"),
                {"parent": expired_fact_id, "child": live_child_fact_id},
            ).scalar_one() == 2
    finally:
        with admin_engine.begin() as db:
            db.execute(text("DELETE FROM conversation_messages WHERE thread_id IN (:expired, :live, :guarded)"),
                       {"expired": expired_thread_id, "live": live_thread_id, "guarded": guarded_thread_id})
            db.execute(text("DELETE FROM conversation_threads WHERE id IN (:expired, :live, :guarded)"),
                       {"expired": expired_thread_id, "live": live_thread_id, "guarded": guarded_thread_id})
            db.execute(text("DELETE FROM business_memory_facts WHERE company_id = :company_id"), {"company_id": fact_guard_company_id})
            db.execute(text("DELETE FROM memberships WHERE company_id IN (:eligible, :guarded, :fact_guard)"),
                       {"eligible": eligible_company_id, "guarded": guarded_company_id, "fact_guard": fact_guard_company_id})
            db.execute(text("DELETE FROM companies WHERE id IN (:eligible, :guarded, :fact_guard)"),
                       {"eligible": eligible_company_id, "guarded": guarded_company_id, "fact_guard": fact_guard_company_id})
            db.execute(text("DELETE FROM users WHERE id IN (:eligible, :guarded, :fact_guard)"),
                       {"eligible": eligible_actor_id, "guarded": disabled_actor_id, "fact_guard": fact_guard_actor_id})
        worker_engine.dispose()
        admin_engine.dispose()
