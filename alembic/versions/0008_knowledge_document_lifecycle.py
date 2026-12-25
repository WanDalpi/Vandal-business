"""Add audited knowledge-document lifecycle and archived-row isolation."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0008_knowledge_document_lifecycle"
down_revision: Union[str, None] = "0007_company_knowledge"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "knowledge_documents",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column("archived_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_knowledge_documents_archived_by_user_id_users",
        "knowledge_documents",
        "users",
        ["archived_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        """
        UPDATE knowledge_documents
        SET archived_at = created_at,
            archived_by_user_id = created_by_user_id
        WHERE status = 'archived'
          AND (archived_at IS NULL OR archived_by_user_id IS NULL)
        """
    )
    op.create_check_constraint(
        "ck_knowledge_documents_archive_metadata",
        "knowledge_documents",
        "(status = 'active' AND archived_at IS NULL AND archived_by_user_id IS NULL) "
        "OR (status = 'archived' AND archived_at IS NOT NULL AND archived_by_user_id IS NOT NULL)",
    )
    op.create_index(
        "ix_knowledge_documents_company_status_created",
        "knowledge_documents",
        ["company_id", "status", "created_at", "id"],
    )

    op.execute("DROP POLICY IF EXISTS knowledge_documents_select_tenant ON knowledge_documents")
    op.execute(
        """
        CREATE POLICY knowledge_documents_select_tenant ON knowledge_documents
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND (
                status = 'active'
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS m
                    WHERE m.company_id = knowledge_documents.company_id
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE
                      AND m.role IN ('owner', 'admin')
                )
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY knowledge_documents_update_admin ON knowledge_documents
        FOR UPDATE
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_documents.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
        )
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_documents.company_id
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
            )
        )
        """
    )

    op.execute(
        """
        CREATE FUNCTION prevent_knowledge_document_identity_changes()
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
                   AND NEW.archived_by_user_id IS DISTINCT FROM
                       nullif(current_setting('app.user_id', true), '')::uuid THEN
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
    op.execute(
        """
        CREATE TRIGGER knowledge_documents_immutable_identity
        BEFORE UPDATE ON knowledge_documents
        FOR EACH ROW
        EXECUTE FUNCTION prevent_knowledge_document_identity_changes()
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT UPDATE ON TABLE knowledge_documents TO vandal_app;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS knowledge_documents_immutable_identity ON knowledge_documents")
    op.execute("DROP FUNCTION IF EXISTS prevent_knowledge_document_identity_changes()")
    op.execute("DROP POLICY IF EXISTS knowledge_documents_update_admin ON knowledge_documents")

    op.execute("DROP POLICY IF EXISTS knowledge_chunks_select_tenant ON knowledge_chunks")
    op.execute(
        """
        CREATE POLICY knowledge_chunks_select_tenant ON knowledge_chunks
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS knowledge_documents_select_tenant ON knowledge_documents")
    op.execute(
        """
        CREATE POLICY knowledge_documents_select_tenant ON knowledge_documents
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                REVOKE UPDATE ON TABLE knowledge_documents FROM vandal_app;
            END IF;
        END
        $$
        """
    )
    op.drop_index("ix_knowledge_documents_company_status_created", table_name="knowledge_documents")
    op.drop_constraint("ck_knowledge_documents_archive_metadata", "knowledge_documents", type_="check")
    op.drop_constraint(
        "fk_knowledge_documents_archived_by_user_id_users",
        "knowledge_documents",
        type_="foreignkey",
    )
    op.drop_column("knowledge_documents", "archived_by_user_id")
    op.drop_column("knowledge_documents", "archived_at")
    op.drop_column("knowledge_documents", "updated_at")
