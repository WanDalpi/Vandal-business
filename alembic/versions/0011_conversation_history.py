"""Add tenant-scoped, expiring conversation history."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0011_conversation_history"
down_revision: Union[str, None] = "0010_knowledge_file_storage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversation_threads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("id", "company_id", name="uq_conversation_threads_id_company"),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 120", name="ck_conversation_threads_title"),
        sa.CheckConstraint("expires_at > created_at", name="ck_conversation_threads_expiry"),
    )
    op.create_index("ix_conversation_threads_company_expiry", "conversation_threads", ["company_id", "expires_at"])
    op.create_index("ix_conversation_threads_creator_created", "conversation_threads", ["created_by_user_id", "created_at"])

    op.create_table(
        "conversation_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("thread_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sender_type", sa.String(16), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSON(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["thread_id", "company_id"],
            ["conversation_threads.id", "conversation_threads.company_id"],
            ondelete="RESTRICT",
            name="fk_conversation_messages_thread_company",
        ),
        sa.UniqueConstraint("thread_id", "sequence_number", name="uq_conversation_messages_thread_sequence"),
        sa.CheckConstraint("sender_type IN ('customer', 'assistant', 'operator')", name="ck_conversation_messages_sender"),
        sa.CheckConstraint("sequence_number > 0", name="ck_conversation_messages_sequence"),
        sa.CheckConstraint("length(content) BETWEEN 1 AND 40000", name="ck_conversation_messages_content"),
    )
    op.create_index(
        "ix_conversation_messages_company_thread_sequence",
        "conversation_messages",
        ["company_id", "thread_id", "sequence_number"],
    )

    op.execute("ALTER TABLE conversation_threads ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_threads FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_messages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_messages FORCE ROW LEVEL SECURITY")

    op.execute("""
        CREATE POLICY conversation_threads_select_visible
        ON conversation_threads FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND EXISTS (
                SELECT 1 FROM public.memberships AS active_member
                WHERE active_member.company_id = conversation_threads.company_id
                  AND active_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND active_member.is_active IS TRUE
            )
            AND (
                created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS admin_member
                    WHERE admin_member.company_id = conversation_threads.company_id
                      AND admin_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND admin_member.is_active IS TRUE
                      AND admin_member.role IN ('owner', 'admin')
                )
            )
        )
    """)
    op.execute("""
        CREATE POLICY conversation_threads_insert_member
        ON conversation_threads FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND expires_at <= created_at + interval '365 days'
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = conversation_threads.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
            )
        )
    """)
    op.execute("""
        CREATE POLICY conversation_messages_select_visible
        ON conversation_messages FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.conversation_threads AS t
                WHERE t.id = conversation_messages.thread_id
                  AND t.company_id = conversation_messages.company_id
            )
        )
    """)
    op.execute("""
        CREATE POLICY conversation_messages_insert_visible
        ON conversation_messages FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND actor_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.conversation_threads AS t
                WHERE t.id = conversation_messages.thread_id
                  AND t.company_id = conversation_messages.company_id
                  AND t.expires_at > now()
            )
        )
    """)
    op.execute("REVOKE ALL ON TABLE conversation_threads, conversation_messages FROM PUBLIC")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE conversation_threads, conversation_messages TO vandal_app;
            END IF;
        END
        $$
    """)


def downgrade() -> None:
    # Temporarily remove FORCE so the restricted migration owner can detect
    # every row before deciding whether destructive downgrade is permitted.
    op.execute("ALTER TABLE conversation_messages NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_threads NO FORCE ROW LEVEL SECURITY")
    has_history = op.get_bind().execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM conversation_threads) OR EXISTS (SELECT 1 FROM conversation_messages)")
    ).scalar()
    if has_history:
        raise RuntimeError("Cannot downgrade while conversation history exists; export or purge it first.")
    op.execute("DROP POLICY IF EXISTS conversation_messages_insert_visible ON conversation_messages")
    op.execute("DROP POLICY IF EXISTS conversation_messages_select_visible ON conversation_messages")
    op.execute("DROP POLICY IF EXISTS conversation_threads_insert_member ON conversation_threads")
    op.execute("DROP POLICY IF EXISTS conversation_threads_select_visible ON conversation_threads")
    op.execute("ALTER TABLE conversation_messages NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_messages DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_threads NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_threads DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_conversation_messages_company_thread_sequence", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index("ix_conversation_threads_creator_created", table_name="conversation_threads")
    op.drop_index("ix_conversation_threads_company_expiry", table_name="conversation_threads")
    op.drop_table("conversation_threads")
