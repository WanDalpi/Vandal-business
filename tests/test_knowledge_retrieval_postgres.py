"""PostgreSQL integration coverage for tenant-scoped semantic retrieval."""
import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db.models import Company, KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentVersion, Membership, User
from app.services.knowledge import retrieve_knowledge

ADMIN_URL = os.getenv("PG_ADMIN_URL", "").strip()
if ADMIN_URL.startswith("postgresql://"):
    ADMIN_URL = ADMIN_URL.replace("postgresql://", "postgresql+psycopg://", 1)
APP_URL = os.getenv("DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not ADMIN_URL or not APP_URL,
    reason="Knowledge retrieval tenant isolation requires PostgreSQL admin and app roles.",
)


def test_retrieve_knowledge_never_returns_a_closer_foreign_tenant_chunk(monkeypatch):
    issuer = "https://knowledge-retrieval-e2e.example/"
    company_a_id, company_b_id = uuid.uuid4(), uuid.uuid4()
    user_a_id, user_b_id = uuid.uuid4(), uuid.uuid4()
    document_a_id, document_b_id, document_archived_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    admin_engine = create_engine(ADMIN_URL)
    app_engine = create_engine(APP_URL)

    vector_a = [0.8, 0.6] + [0.0] * 1534
    vector_b = [1.0, 0.0] + [0.0] * 1534
    query_vector = [1.0, 0.0] + [0.0] * 1534

    try:
        with Session(admin_engine) as admin:
            admin.add_all([
                Company(id=company_a_id, company_name="RAG Tenant A", industry="Test"),
                Company(id=company_b_id, company_name="RAG Tenant B", industry="Test"),
                User(id=user_a_id, issuer=issuer, subject=f"tenant-a-{user_a_id}", status="active"),
                User(id=user_b_id, issuer=issuer, subject=f"tenant-b-{user_b_id}", status="active"),
            ])
            admin.flush()
            admin.add_all([
                Membership(user_id=user_a_id, company_id=company_a_id, role="owner", is_active=True),
                Membership(user_id=user_b_id, company_id=company_b_id, role="owner", is_active=True),
                KnowledgeDocument(
                    id=document_a_id, company_id=company_a_id, created_by_user_id=user_a_id,
                    title="Tenant A active knowledge", status="active",
                ),
                KnowledgeDocument(
                    id=document_b_id, company_id=company_b_id, created_by_user_id=user_b_id,
                    title="Tenant B active knowledge", status="active",
                ),
                KnowledgeDocument(
                    id=document_archived_id, company_id=company_a_id, created_by_user_id=user_a_id,
                    title="Tenant A archived knowledge", status="archived",
                    archived_at=datetime.now(timezone.utc), archived_by_user_id=user_a_id,
                ),
            ])
            admin.flush()
            admin.add_all([
                KnowledgeDocumentVersion(
                    company_id=company_a_id, document_id=document_a_id, version_number=1,
                    title="Tenant A active knowledge", source_type="manual_text", language="en",
                    created_by_user_id=user_a_id, change_note="RAG test fixture",
                ),
                KnowledgeDocumentVersion(
                    company_id=company_b_id, document_id=document_b_id, version_number=1,
                    title="Tenant B active knowledge", source_type="manual_text", language="en",
                    created_by_user_id=user_b_id, change_note="RAG test fixture",
                ),
                KnowledgeDocumentVersion(
                    company_id=company_a_id, document_id=document_archived_id, version_number=1,
                    title="Tenant A archived knowledge", source_type="manual_text", language="en",
                    created_by_user_id=user_a_id, change_note="RAG test fixture",
                ),
            ])
            admin.flush()
            admin.add_all([
                KnowledgeChunk(
                    company_id=company_a_id, document_id=document_a_id, version_number=1, chunk_index=0,
                    content="Tenant A verified excerpt.", language="en", embedding=vector_a,
                ),
                KnowledgeChunk(
                    company_id=company_b_id, document_id=document_b_id, version_number=1, chunk_index=0,
                    content="Tenant B secret excerpt.", language="en", embedding=vector_b,
                ),
                KnowledgeChunk(
                    company_id=company_a_id, document_id=document_archived_id, version_number=1, chunk_index=0,
                    content="Archived Tenant A excerpt.", language="en", embedding=query_vector,
                ),
            ])
            admin.commit()

        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        monkeypatch.setattr("app.services.knowledge.embed_texts", lambda _texts: [query_vector])
        with Session(app_engine) as app_db:
            app_db.execute(text("SELECT set_config('app.user_id', :value, true)"), {"value": str(user_a_id)})
            app_db.execute(text("SELECT set_config('app.company_id', :value, true)"), {"value": str(company_a_id)})
            hits = retrieve_knowledge(
                app_db, company_id=company_a_id, query="Which policy applies?", limit=5
            )
            assert len(hits) == 1
            assert hits[0].document_id == str(document_a_id)
            assert hits[0].excerpt == "Tenant A verified excerpt."
            assert hits[0].similarity == pytest.approx(0.8, abs=1e-4)
            assert all("Tenant B" not in hit.excerpt for hit in hits)
            app_db.rollback()
    finally:
        with Session(admin_engine) as admin:
            admin.execute(
                KnowledgeChunk.__table__.delete().where(
                    KnowledgeChunk.company_id.in_([company_a_id, company_b_id])
                )
            )
            admin.execute(
                KnowledgeDocumentVersion.__table__.delete().where(
                    KnowledgeDocumentVersion.company_id.in_([company_a_id, company_b_id])
                )
            )
            admin.execute(
                KnowledgeDocument.__table__.delete().where(
                    KnowledgeDocument.company_id.in_([company_a_id, company_b_id])
                )
            )
            admin.execute(
                Membership.__table__.delete().where(
                    Membership.company_id.in_([company_a_id, company_b_id])
                )
            )
            admin.execute(User.__table__.delete().where(User.id.in_([user_a_id, user_b_id])))
            admin.execute(Company.__table__.delete().where(Company.id.in_([company_a_id, company_b_id])))
            admin.commit()
        admin_engine.dispose()
        app_engine.dispose()
