"""Add isolated persistent history for general assistant chat.

Revision ID: 0018_assistant_chat_history
Revises: 0017_retention_guard
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0018_assistant_chat_history"
down_revision: Union[str, None] = "0017_retention_guard"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assistant_chat_threads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False, server_default="New conversation"),
        sa.Column("last_sequence", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("id", "company_id", name="uq_assistant_chat_threads_id_company"),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 120", name="ck_assistant_chat_threads_title"),
        sa.CheckConstraint("last_sequence >= 0", name="ck_assistant_chat_threads_last_sequence"),
        sa.CheckConstraint("expires_at > created_at AND expires_at <= created_at + interval '365 days'", name="ck_assistant_chat_threads_expiry"),
    )
    op.create_index("ix_assistant_chat_threads_company_expiry", "assistant_chat_threads", ["company_id", "expires_at"])
    op.create_index("ix_assistant_chat_threads_creator_updated", "assistant_chat_threads", ["company_id", "created_by_user_id", "updated_at"])

    op.create_table(
        "assistant_chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("thread_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["thread_id", "company_id"],
            ["assistant_chat_threads.id", "assistant_chat_threads.company_id"],
            ondelete="RESTRICT",
            name="fk_assistant_chat_messages_thread_company",
        ),
        sa.UniqueConstraint("thread_id", "sequence_number", name="uq_assistant_chat_messages_thread_sequence"),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_chat_messages_role"),
        sa.CheckConstraint("sequence_number > 0", name="ck_assistant_chat_messages_sequence"),
        sa.CheckConstraint("length(content) BETWEEN 1 AND 8000", name="ck_assistant_chat_messages_content"),
        sa.CheckConstraint("json_typeof(metadata) = 'object'", name="ck_assistant_chat_messages_metadata_object"),
    )
    op.create_index(
        "ix_assistant_chat_messages_company_thread_sequence",
        "assistant_chat_messages",
        ["company_id", "thread_id", "sequence_number"],
    )

    # Private metadata-only audit. The application role receives no access.
    op.create_table(
        "assistant_chat_delete_audit",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("thread_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("messages_deleted", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("messages_deleted >= 0", name="ck_assistant_chat_delete_audit_messages"),
    )
    op.execute("REVOKE ALL ON TABLE public.assistant_chat_delete_audit FROM PUBLIC")
    op.execute("""
        DO $audit_privileges$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                REVOKE ALL ON public.assistant_chat_delete_audit FROM vandal_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_retention_worker') THEN
                REVOKE ALL ON public.assistant_chat_delete_audit FROM vandal_retention_worker;
            END IF;
        END
        $audit_privileges$
    """)

    for table in ("assistant_chat_threads", "assistant_chat_messages"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")

    op.execute("""
        CREATE POLICY assistant_chat_threads_select_visible
        ON public.assistant_chat_threads FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND EXISTS (
                SELECT 1 FROM public.memberships AS active_member
                 WHERE active_member.company_id = assistant_chat_threads.company_id
                   AND active_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                   AND active_member.is_active IS TRUE
            )
            AND (
                created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS admin_member
                     WHERE admin_member.company_id = assistant_chat_threads.company_id
                       AND admin_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                       AND admin_member.is_active IS TRUE
                       AND admin_member.role IN ('owner', 'admin')
                )
            )
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_threads_insert_owner
        ON public.assistant_chat_threads FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND expires_at > now()
            AND expires_at <= created_at + interval '365 days'
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                 WHERE m.company_id = assistant_chat_threads.company_id
                   AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                   AND m.is_active IS TRUE
            )
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_threads_update_owner
        ON public.assistant_chat_threads FOR UPDATE
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND (
                created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS m
                     WHERE m.company_id = assistant_chat_threads.company_id
                       AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                       AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
                )
            )
        )
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND expires_at <= created_at + interval '365 days'
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_threads_delete_executor_select
        ON public.assistant_chat_threads FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND current_setting('app.assistant_chat_delete', true) = 'true'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_threads_delete_executor
        ON public.assistant_chat_threads FOR DELETE USING (
            current_user = 'vandal_migrator'
            AND current_setting('app.assistant_chat_delete', true) = 'true'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)

    op.execute("""
        CREATE POLICY assistant_chat_messages_select_visible
        ON public.assistant_chat_messages FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.assistant_chat_threads AS t
                 WHERE t.id = assistant_chat_messages.thread_id
                   AND t.company_id = assistant_chat_messages.company_id
            )
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_messages_insert_owner
        ON public.assistant_chat_messages FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND actor_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.assistant_chat_threads AS t
                 WHERE t.id = assistant_chat_messages.thread_id
                   AND t.company_id = assistant_chat_messages.company_id
                   AND t.created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                   AND t.expires_at > now()
            )
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_messages_delete_executor_select
        ON public.assistant_chat_messages FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND current_setting('app.assistant_chat_delete', true) = 'true'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY assistant_chat_messages_delete_executor
        ON public.assistant_chat_messages FOR DELETE USING (
            current_user = 'vandal_migrator'
            AND current_setting('app.assistant_chat_delete', true) = 'true'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)

    op.execute("REVOKE ALL ON TABLE public.assistant_chat_threads, public.assistant_chat_messages FROM PUBLIC")
    op.execute("""
        DO $grants$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON public.assistant_chat_threads TO vandal_app;
                GRANT UPDATE (title, last_sequence, updated_at) ON public.assistant_chat_threads TO vandal_app;
                GRANT SELECT, INSERT ON public.assistant_chat_messages TO vandal_app;
                REVOKE DELETE ON public.assistant_chat_threads, public.assistant_chat_messages FROM vandal_app;
                REVOKE ALL ON public.assistant_chat_delete_audit FROM vandal_app;
            END IF;
        END
        $grants$
    """)

    op.execute("""
        CREATE FUNCTION public.delete_assistant_chat_thread(p_company_id uuid, p_thread_id uuid)
        RETURNS jsonb
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $delete$
        DECLARE
            actor_id uuid;
            actor_role text;
            thread_creator_id uuid;
            deleted_messages integer := 0;
            deleted_threads integer := 0;
        BEGIN
            actor_id := nullif(current_setting('app.user_id', true), '')::uuid;
            IF actor_id IS NULL
               OR nullif(current_setting('app.company_id', true), '')::uuid IS DISTINCT FROM p_company_id THEN
                RETURN NULL;
            END IF;

            SELECT m.role INTO actor_role
              FROM public.memberships AS m
             WHERE m.company_id = p_company_id
               AND m.user_id = actor_id
               AND m.is_active IS TRUE;
            IF actor_role IS NULL THEN
                RETURN NULL;
            END IF;

            PERFORM set_config('app.assistant_chat_delete', 'true', true);

            SELECT t.created_by_user_id INTO thread_creator_id
              FROM public.assistant_chat_threads AS t
             WHERE t.id = p_thread_id AND t.company_id = p_company_id;
            IF thread_creator_id IS NULL THEN
                RETURN NULL;
            END IF;
            IF actor_role NOT IN ('owner', 'admin') AND thread_creator_id IS DISTINCT FROM actor_id THEN
                RETURN NULL;
            END IF;

            DELETE FROM public.assistant_chat_messages
             WHERE company_id = p_company_id AND thread_id = p_thread_id;
            GET DIAGNOSTICS deleted_messages = ROW_COUNT;

            DELETE FROM public.assistant_chat_threads
             WHERE company_id = p_company_id AND id = p_thread_id;
            GET DIAGNOSTICS deleted_threads = ROW_COUNT;

            INSERT INTO public.assistant_chat_delete_audit (
                company_id, actor_user_id, thread_id, messages_deleted
            ) VALUES (
                p_company_id, actor_id, p_thread_id, deleted_messages
            );

            RETURN jsonb_build_object(
                'deleted', deleted_threads = 1,
                'threads_deleted', deleted_threads,
                'messages_deleted', deleted_messages
            );
        END
        $delete$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.delete_assistant_chat_thread(uuid, uuid) FROM PUBLIC")
    op.execute("""
        DO $function_grants$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT EXECUTE ON FUNCTION public.delete_assistant_chat_thread(uuid, uuid) TO vandal_app;
            END IF;
        END
        $function_grants$
    """)


def downgrade() -> None:
    # Temporarily remove FORCE so the table owner can detect every row before
    # deciding whether destructive downgrade is permitted.
    op.execute("ALTER TABLE public.assistant_chat_messages NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.assistant_chat_threads NO FORCE ROW LEVEL SECURITY")
    bind = op.get_bind()
    has_data = bind.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM public.assistant_chat_threads) "
        "OR EXISTS (SELECT 1 FROM public.assistant_chat_messages)"
    )).scalar()
    if has_data:
        raise RuntimeError("Cannot downgrade while assistant chat history exists; export or purge it first.")

    op.execute("DROP FUNCTION IF EXISTS public.delete_assistant_chat_thread(uuid, uuid)")
    for policy, table in (
        ("assistant_chat_messages_delete_executor", "assistant_chat_messages"),
        ("assistant_chat_messages_delete_executor_select", "assistant_chat_messages"),
        ("assistant_chat_messages_insert_owner", "assistant_chat_messages"),
        ("assistant_chat_messages_select_visible", "assistant_chat_messages"),
        ("assistant_chat_threads_delete_executor", "assistant_chat_threads"),
        ("assistant_chat_threads_delete_executor_select", "assistant_chat_threads"),
        ("assistant_chat_threads_update_owner", "assistant_chat_threads"),
        ("assistant_chat_threads_insert_owner", "assistant_chat_threads"),
        ("assistant_chat_threads_select_visible", "assistant_chat_threads"),
    ):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON public.{table}")

    op.drop_index("ix_assistant_chat_messages_company_thread_sequence", table_name="assistant_chat_messages")
    op.drop_table("assistant_chat_messages")
    op.drop_index("ix_assistant_chat_threads_creator_updated", table_name="assistant_chat_threads")
    op.drop_index("ix_assistant_chat_threads_company_expiry", table_name="assistant_chat_threads")
    op.drop_table("assistant_chat_threads")
    op.drop_table("assistant_chat_delete_audit")
