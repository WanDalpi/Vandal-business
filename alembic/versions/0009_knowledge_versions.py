"""Add immutable knowledge document versions."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0009_knowledge_versions"
down_revision: Union[str, None] = "0008_knowledge_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "knowledge_documents",
        sa.Column("current_version_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_check_constraint(
        "ck_knowledge_documents_current_version",
        "knowledge_documents",
        "current_version_number > 0",
    )
    op.add_column(
        "knowledge_chunks",
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_check_constraint(
        "ck_knowledge_chunks_version_number",
        "knowledge_chunks",
        "version_number > 0",
    )

    op.create_table(
        "knowledge_document_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("language", sa.String(length=20), nullable=False, server_default="und"),
        sa.Column("content_text", sa.Text(), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("change_note", sa.String(length=500), nullable=True),
        sa.UniqueConstraint("document_id", "version_number", name="uq_knowledge_document_versions_document_number"),
        sa.CheckConstraint("version_number > 0", name="ck_knowledge_document_versions_number"),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 200", name="ck_knowledge_document_versions_title"),
        sa.CheckConstraint("source_type IN ('manual_text')", name="ck_knowledge_document_versions_source_type"),
        sa.CheckConstraint("length(content_text) <= 100000 OR content_text IS NULL", name="ck_knowledge_document_versions_content_length"),
        sa.CheckConstraint("length(content_sha256) = 64 OR content_sha256 IS NULL", name="ck_knowledge_document_versions_hash_length"),
    )
    op.create_index(
        "ix_knowledge_document_versions_company_document",
        "knowledge_document_versions",
        ["company_id", "document_id", "version_number"],
    )

    # The migration role owns the tenant table. Temporarily remove FORCE so it
    # can backfill immutable version-1 metadata; DDL locks are held until FORCE
    # is restored and the migration transaction commits.
    op.execute("ALTER TABLE knowledge_documents NO FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        INSERT INTO knowledge_document_versions (
            id, company_id, document_id, version_number, title, source_type,
            language, content_text, content_sha256, created_by_user_id, created_at, change_note
        )
        SELECT
            gen_random_uuid(), company_id, id, 1, title, source_type,
            'und', NULL, NULL, created_by_user_id, created_at,
            'Legacy version metadata; original text remains in version-1 chunks'
        FROM knowledge_documents
        """
    )
    op.execute("ALTER TABLE knowledge_documents FORCE ROW LEVEL SECURITY")

    op.create_foreign_key(
        "fk_knowledge_chunks_document_version",
        "knowledge_chunks",
        "knowledge_document_versions",
        ["document_id", "version_number"],
        ["document_id", "version_number"],
        ondelete="RESTRICT",
    )
    op.drop_constraint("uq_knowledge_chunks_document_index", "knowledge_chunks", type_="unique")
    op.create_unique_constraint(
        "uq_knowledge_chunks_document_version_index",
        "knowledge_chunks",
        ["document_id", "version_number", "chunk_index"],
    )

    op.execute("ALTER TABLE knowledge_document_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_document_versions FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY knowledge_document_versions_select_tenant
        ON knowledge_document_versions
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_document_versions.document_id
                  AND d.company_id = knowledge_document_versions.company_id
                  AND (
                      d.current_version_number = knowledge_document_versions.version_number
                      OR EXISTS (
                          SELECT 1 FROM public.memberships AS m
                          WHERE m.company_id = d.company_id
                            AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                            AND m.is_active IS TRUE
                            AND m.role IN ('owner', 'admin')
                      )
                  )
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY knowledge_document_versions_insert_admin
        ON knowledge_document_versions
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_document_versions.document_id
                  AND d.company_id = knowledge_document_versions.company_id
                  AND d.status = 'active'
            )
            AND knowledge_document_versions.created_by_user_id =
                nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_document_versions.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
        )
        """
    )

    op.execute("DROP POLICY IF EXISTS knowledge_chunks_select_tenant ON knowledge_chunks")
    op.execute(
        """
        CREATE POLICY knowledge_chunks_select_tenant ON knowledge_chunks
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_chunks.document_id
                  AND d.company_id = knowledge_chunks.company_id
                  AND (
                      d.current_version_number = knowledge_chunks.version_number
                      OR EXISTS (
                          SELECT 1 FROM public.memberships AS m
                          WHERE m.company_id = d.company_id
                            AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                            AND m.is_active IS TRUE
                            AND m.role IN ('owner', 'admin')
                      )
                  )
            )
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS knowledge_chunks_insert_admin ON knowledge_chunks")
    op.execute(
        """
        CREATE POLICY knowledge_chunks_insert_admin ON knowledge_chunks
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_chunks.document_id
                  AND d.company_id = knowledge_chunks.company_id
                  AND d.status = 'active'
                  AND d.current_version_number = knowledge_chunks.version_number
            )
            AND EXISTS (
                SELECT 1 FROM public.knowledge_document_versions AS v
                WHERE v.document_id = knowledge_chunks.document_id
                  AND v.company_id = knowledge_chunks.company_id
                  AND v.version_number = knowledge_chunks.version_number
            )
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_chunks.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
        )
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_knowledge_document_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            IF ROW(
                NEW.id, NEW.company_id, NEW.created_by_user_id, NEW.source_type, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.company_id, OLD.created_by_user_id, OLD.source_type, OLD.created_at
            ) THEN
                RAISE EXCEPTION 'Knowledge document identity fields are immutable'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.status IS DISTINCT FROM OLD.status THEN
                IF NEW.status = 'archived'
                   AND (
                       NEW.archived_at IS NULL
                       OR NEW.archived_by_user_id IS DISTINCT FROM
                           nullif(current_setting('app.user_id', true), '')::uuid
                   ) THEN
                    RAISE EXCEPTION 'Archiving actor must match the authenticated user context'
                        USING ERRCODE = 'check_violation';
                END IF;
                IF NEW.status = 'active'
                   AND (NEW.archived_at IS NOT NULL OR NEW.archived_by_user_id IS NOT NULL) THEN
                    RAISE EXCEPTION 'Restored documents cannot retain archive metadata'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF ROW(NEW.archived_at, NEW.archived_by_user_id)
                  IS DISTINCT FROM ROW(OLD.archived_at, OLD.archived_by_user_id) THEN
                RAISE EXCEPTION 'Archive metadata can change only with a lifecycle transition'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.current_version_number IS DISTINCT FROM OLD.current_version_number THEN
                IF NEW.status <> 'active'
                   OR NEW.current_version_number <> OLD.current_version_number + 1 THEN
                    RAISE EXCEPTION 'Document versions must advance exactly one step on active documents'
                        USING ERRCODE = 'check_violation';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM public.knowledge_document_versions AS v
                    WHERE v.document_id = NEW.id
                      AND v.company_id = NEW.company_id
                      AND v.version_number = NEW.current_version_number
                ) THEN
                    RAISE EXCEPTION 'Current document version must exist before activation'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE knowledge_document_versions TO vandal_app;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS knowledge_chunks_insert_admin ON knowledge_chunks")
    op.execute("DROP POLICY IF EXISTS knowledge_chunks_select_tenant ON knowledge_chunks")
    op.execute("DROP POLICY IF EXISTS knowledge_document_versions_insert_admin ON knowledge_document_versions")
    op.execute("DROP POLICY IF EXISTS knowledge_document_versions_select_tenant ON knowledge_document_versions")

    op.execute(
        """
        CREATE POLICY knowledge_chunks_select_tenant ON knowledge_chunks
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_chunks.document_id
                  AND d.company_id = knowledge_chunks.company_id
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY knowledge_chunks_insert_admin ON knowledge_chunks
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_chunks.document_id
                  AND d.company_id = knowledge_chunks.company_id
                  AND d.status = 'active'
            )
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_chunks.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
        )
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_knowledge_document_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            IF ROW(
                NEW.id, NEW.company_id, NEW.created_by_user_id, NEW.source_type, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.company_id, OLD.created_by_user_id, OLD.source_type, OLD.created_at
            ) THEN
                RAISE EXCEPTION 'Knowledge document identity fields are immutable'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.status IS DISTINCT FROM OLD.status THEN
                IF NEW.status = 'archived'
                   AND (
                       NEW.archived_at IS NULL
                       OR NEW.archived_by_user_id IS DISTINCT FROM
                           nullif(current_setting('app.user_id', true), '')::uuid
                   ) THEN
                    RAISE EXCEPTION 'Archiving actor must match the authenticated user context'
                        USING ERRCODE = 'check_violation';
                END IF;
                IF NEW.status = 'active'
                   AND (NEW.archived_at IS NOT NULL OR NEW.archived_by_user_id IS NOT NULL) THEN
                    RAISE EXCEPTION 'Restored documents cannot retain archive metadata'
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF ROW(NEW.archived_at, NEW.archived_by_user_id)
                  IS DISTINCT FROM ROW(OLD.archived_at, OLD.archived_by_user_id) THEN
                RAISE EXCEPTION 'Archive metadata can change only with a lifecycle transition'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )

    op.drop_constraint("fk_knowledge_chunks_document_version", "knowledge_chunks", type_="foreignkey")
    op.drop_constraint("uq_knowledge_chunks_document_version_index", "knowledge_chunks", type_="unique")
    op.create_unique_constraint(
        "uq_knowledge_chunks_document_index",
        "knowledge_chunks",
        ["document_id", "chunk_index"],
    )
    op.drop_column("knowledge_chunks", "version_number")
    op.drop_table("knowledge_document_versions")
    op.drop_constraint("ck_knowledge_documents_current_version", "knowledge_documents", type_="check")
    op.drop_column("knowledge_documents", "current_version_number")
