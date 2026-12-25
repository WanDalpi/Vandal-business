"""Add private, scanned knowledge document file storage."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0010_knowledge_file_storage"
down_revision: Union[str, None] = "0009_knowledge_versions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_knowledge_documents_source_type", "knowledge_documents", type_="check")
    op.create_check_constraint(
        "ck_knowledge_documents_source_type",
        "knowledge_documents",
        "source_type IN ('manual_text', 'file_upload')",
    )
    op.drop_constraint("ck_knowledge_document_versions_source_type", "knowledge_document_versions", type_="check")
    op.create_check_constraint(
        "ck_knowledge_document_versions_source_type",
        "knowledge_document_versions",
        "source_type IN ('manual_text', 'file_upload')",
    )
    op.add_column("knowledge_document_versions", sa.Column("original_filename", sa.String(length=255), nullable=True))
    op.add_column("knowledge_document_versions", sa.Column("media_type", sa.String(length=127), nullable=True))
    op.add_column("knowledge_document_versions", sa.Column("file_size_bytes", sa.Integer(), nullable=True))
    op.add_column("knowledge_document_versions", sa.Column("file_sha256", sa.String(length=64), nullable=True))
    op.create_check_constraint(
        "ck_knowledge_document_versions_file_metadata",
        "knowledge_document_versions",
        "(source_type = 'manual_text' AND original_filename IS NULL AND media_type IS NULL "
        "AND file_size_bytes IS NULL AND file_sha256 IS NULL) OR "
        "(source_type = 'file_upload' AND original_filename IS NOT NULL AND media_type IS NOT NULL "
        "AND file_size_bytes BETWEEN 1 AND 10485760 AND length(file_sha256) = 64)",
    )

    op.create_table(
        "knowledge_document_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("document_id", "version_number", name="uq_knowledge_document_files_document_version"),
        sa.ForeignKeyConstraint(
            ["document_id", "version_number"],
            ["knowledge_document_versions.document_id", "knowledge_document_versions.version_number"],
            ondelete="RESTRICT",
            name="fk_knowledge_document_files_version",
        ),
        sa.CheckConstraint("octet_length(content) <= 10485760", name="ck_knowledge_document_files_size"),
    )
    op.create_index(
        "ix_knowledge_document_files_company_document",
        "knowledge_document_files",
        ["company_id", "document_id"],
    )
    op.execute("ALTER TABLE knowledge_document_files ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_document_files FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY knowledge_document_files_select_admin
        ON knowledge_document_files
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_document_files.document_id
                  AND d.company_id = knowledge_document_files.company_id
            )
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_document_files.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY knowledge_document_files_insert_admin
        ON knowledge_document_files
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.knowledge_documents AS d
                WHERE d.id = knowledge_document_files.document_id
                  AND d.company_id = knowledge_document_files.company_id
                  AND d.status = 'active'
            )
            AND EXISTS (
                SELECT 1 FROM public.knowledge_document_versions AS v
                WHERE v.document_id = knowledge_document_files.document_id
                  AND v.company_id = knowledge_document_files.company_id
                  AND v.version_number = knowledge_document_files.version_number
                  AND v.source_type = 'file_upload'
            )
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = knowledge_document_files.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
        )
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE knowledge_document_files TO vandal_app;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE knowledge_document_versions NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_document_files NO FORCE ROW LEVEL SECURITY")
    has_uploaded_versions = op.get_bind().execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM knowledge_document_versions WHERE source_type = 'file_upload') "
            "OR EXISTS (SELECT 1 FROM knowledge_document_files)"
        )
    ).scalar()
    if has_uploaded_versions:
        raise RuntimeError(
            "Cannot downgrade while uploaded document versions exist; export or remove file data first."
        )
    op.execute("DROP POLICY IF EXISTS knowledge_document_files_insert_admin ON knowledge_document_files")
    op.execute("DROP POLICY IF EXISTS knowledge_document_files_select_admin ON knowledge_document_files")
    op.drop_table("knowledge_document_files")
    op.drop_constraint("ck_knowledge_document_versions_file_metadata", "knowledge_document_versions", type_="check")
    op.drop_column("knowledge_document_versions", "file_sha256")
    op.drop_column("knowledge_document_versions", "file_size_bytes")
    op.drop_column("knowledge_document_versions", "media_type")
    op.drop_column("knowledge_document_versions", "original_filename")
    op.drop_constraint("ck_knowledge_document_versions_source_type", "knowledge_document_versions", type_="check")
    op.create_check_constraint(
        "ck_knowledge_document_versions_source_type",
        "knowledge_document_versions",
        "source_type IN ('manual_text')",
    )
    op.drop_constraint("ck_knowledge_documents_source_type", "knowledge_documents", type_="check")
    op.create_check_constraint(
        "ck_knowledge_documents_source_type",
        "knowledge_documents",
        "source_type IN ('manual_text')",
    )
