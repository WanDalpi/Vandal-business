import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db.models import Company, ConversationMessage, ConversationThread, Membership, User


ADMIN_URL = os.getenv("PG_ADMIN_URL", "").strip()
RETENTION_URL = os.getenv("RETENTION_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not ADMIN_URL or not RETENTION_URL,
    reason="PostgreSQL retention worker test requires admin and dedicated worker URLs.",
)


def test_scheduled_retention_worker_is_least_privilege_and_purges_expired_tenant_data():
    admin_engine = create_engine(ADMIN_URL)
    worker_engine = create_engine(RETENTION_URL)
    company_id, actor_id, thread_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)

    try:
        with Session(admin_engine) as db:
            db.add_all([
                Company(id=company_id, company_name="Retention Worker Test", industry="Test"),
                User(id=actor_id, issuer="https://retention-worker.test/", subject=str(actor_id)),
            ])
            db.flush()
            db.add(Membership(user_id=actor_id, company_id=company_id, role="owner", is_active=True))
            db.add(
                ConversationThread(
                    id=thread_id,
                    company_id=company_id,
                    created_by_user_id=actor_id,
                    title="Synthetic retention worker test",
                    created_at=now - timedelta(days=2),
                    expires_at=now - timedelta(days=1),
                )
            )
            db.flush()
            db.add(
                ConversationMessage(
                    company_id=company_id,
                    thread_id=thread_id,
                    actor_user_id=actor_id,
                    sender_type="customer",
                    sequence_number=1,
                    content="Synthetic message for retention worker test",
                    created_at=now - timedelta(days=2),
                )
            )
            db.commit()

        with worker_engine.connect() as db:
            assert db.execute(text("SELECT session_user")).scalar_one() == "vandal_retention_worker"
            role = db.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = session_user")
            ).one()
            assert role.rolsuper is False
            assert role.rolbypassrls is False
            assert db.execute(
                text("SELECT has_function_privilege(session_user, 'public.run_scheduled_conversation_retention(integer)', 'EXECUTE')")
            ).scalar_one() is True
            for table, privilege in (
                ("public.memberships", "SELECT"),
                ("public.conversation_threads", "SELECT"),
                ("public.conversation_threads", "DELETE"),
                ("public.conversation_messages", "DELETE"),
                ("public.retention_worker_audit", "SELECT"),
            ):
                assert db.execute(
                    text("SELECT has_table_privilege(session_user, :table_name, :privilege)"),
                    {"table_name": table, "privilege": privilege},
                ).scalar_one() is False

            result = db.execute(
                text("SELECT public.run_scheduled_conversation_retention(50)")
            ).scalar_one()
            db.commit()

        assert result["companies_processed"] >= 1
        assert result["threads_deleted"] == 1
        assert result["messages_deleted"] == 1
        assert result["has_more"] is False

        with admin_engine.connect() as db:
            assert db.execute(
                text("SELECT count(*) FROM conversation_threads WHERE id = :id"),
                {"id": thread_id},
            ).scalar_one() == 0
            assert db.execute(
                text("SELECT count(*) FROM conversation_messages WHERE thread_id = :id"),
                {"id": thread_id},
            ).scalar_one() == 0
            audit = db.execute(
                text(
                    "SELECT threads_deleted, messages_deleted, has_more "
                    "FROM retention_worker_audit WHERE company_id = :company_id "
                    "ORDER BY id DESC LIMIT 1"
                ),
                {"company_id": company_id},
            ).one()
            assert audit.threads_deleted == 1
            assert audit.messages_deleted == 1
            assert audit.has_more is False
    finally:
        with admin_engine.begin() as db:
            db.execute(text("DELETE FROM conversation_messages WHERE thread_id = :id"), {"id": thread_id})
            db.execute(text("DELETE FROM conversation_threads WHERE id = :id"), {"id": thread_id})
            db.execute(text("DELETE FROM memberships WHERE company_id = :id"), {"id": company_id})
            db.execute(text("DELETE FROM companies WHERE id = :id"), {"id": company_id})
            db.execute(text("DELETE FROM users WHERE id = :id"), {"id": actor_id})
        worker_engine.dispose()
        admin_engine.dispose()
