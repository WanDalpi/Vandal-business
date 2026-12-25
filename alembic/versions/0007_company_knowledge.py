"""Add tenant-scoped company knowledge documents and vector chunks.
Revision ID: 0007_company_knowledge
Revises: 0006_operator_account_lifecycle
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0007_company_knowledge"
down_revision: Union[str, None] = "0006_operator_account_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
                RAISE EXCEPTION 'pgvector extension must be provisioned by a DBA before this migration';
            END IF;
        END
        $$;
    """)
    op.create_table(
        "knowledge_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="manual_text"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 200", name="ck_knowledge_documents_title"),
        sa.CheckConstraint("source_type IN ('manual_text')", name="ck_knowledge_documents_source_type"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_knowledge_documents_status"),
    )
    op.create_index("ix_knowledge_documents_company_id", "knowledge_documents", ["company_id"])
    op.create_index("ix_knowledge_documents_created_at", "knowledge_documents", ["created_at"])

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("language", sa.String(20), nullable=False, server_default="und"),
        sa.Column("embedding", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_id"], ["knowledge_documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_knowledge_chunks_document_index"),
        sa.CheckConstraint("chunk_index >= 0", name="ck_knowledge_chunks_index"),
        sa.CheckConstraint("length(content) BETWEEN 1 AND 12000", name="ck_knowledge_chunks_content"),
    )
    op.execute("ALTER TABLE knowledge_chunks ALTER COLUMN embedding TYPE vector(1536) USING embedding::vector(1536)")
    op.create_index("ix_knowledge_chunks_company_id", "knowledge_chunks", ["company_id"])
    op.create_index("ix_knowledge_chunks_document_id", "knowledge_chunks", ["document_id"])
    op.execute("CREATE INDEX ix_knowledge_chunks_embedding_hnsw ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)")

    for table in ("knowledge_documents", "knowledge_chunks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    op.execute("""
        CREATE POLICY knowledge_documents_select_tenant ON knowledge_documents
        FOR SELECT USING (company_id = nullif(current_setting('app.company_id', true), '')::uuid)
    """)
    op.execute("""
        CREATE POLICY knowledge_documents_insert_admin ON knowledge_documents
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_documents.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)
    op.execute("""
        CREATE POLICY knowledge_chunks_select_tenant ON knowledge_chunks
        FOR SELECT USING (company_id = nullif(current_setting('app.company_id', true), '')::uuid)
    """)
    op.execute("""
        CREATE POLICY knowledge_chunks_insert_admin ON knowledge_chunks
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_chunks.document_id
                  AND d.company_id = knowledge_chunks.company_id AND d.status = 'active'
            )
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_chunks.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)
    op.execute("REVOKE ALL ON TABLE knowledge_documents, knowledge_chunks FROM PUBLIC")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE knowledge_documents, knowledge_chunks TO vandal_app;
            END IF;
        END
        $$;
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS knowledge_chunks_insert_admin ON knowledge_chunks")
    op.execute("DROP POLICY IF EXISTS knowledge_chunks_select_tenant ON knowledge_chunks")
    op.execute("DROP POLICY IF EXISTS knowledge_documents_insert_admin ON knowledge_documents")
    op.execute("DROP POLICY IF EXISTS knowledge_documents_select_tenant ON knowledge_documents")
    op.execute("ALTER TABLE knowledge_chunks NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_chunks DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_documents NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_documents DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_knowledge_chunks_embedding_hnsw", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_document_id", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_company_id", table_name="knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_index("ix_knowledge_documents_created_at", table_name="knowledge_documents")
    op.drop_index("ix_knowledge_documents_company_id", table_name="knowledge_documents")
    op.drop_table("knowledge_documents")
