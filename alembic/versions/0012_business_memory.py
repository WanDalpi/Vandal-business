"""Add provenance-aware summaries and reviewed business memory facts."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0012_business_memory"
down_revision: Union[str, None] = "0011_conversation_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversation_summaries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("source_message_ids", postgresql.JSON(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("source_through_sequence", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_review"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id", "company_id"], ["conversation_threads.id", "conversation_threads.company_id"], ondelete="RESTRICT", name="fk_conversation_summaries_thread_company"),
        sa.CheckConstraint("length(summary_text) BETWEEN 1 AND 4000", name="ck_conversation_summaries_text"),
        sa.CheckConstraint("source_through_sequence > 0", name="ck_conversation_summaries_source_sequence"),
        sa.CheckConstraint("status IN ('pending_review', 'approved', 'rejected')", name="ck_conversation_summaries_status"),
        sa.CheckConstraint("expires_at > created_at", name="ck_conversation_summaries_expiry"),
        sa.UniqueConstraint("conversation_id", "source_through_sequence", name="uq_conversation_summaries_thread_sequence"),
    )
    op.create_index("ix_conversation_summaries_company_status", "conversation_summaries", ["company_id", "status", "expires_at"])

    op.create_table(
        "business_memory_facts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fact_text", sa.Text(), nullable=False),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("scope", sa.String(120), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_review"),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column("source_conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversation_threads.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("source_message_ids", postgresql.JSON(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.8"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_fact_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(fact_text) BETWEEN 1 AND 2000", name="ck_business_memory_facts_text"),
        sa.CheckConstraint("category IN ('service', 'pricing', 'hours', 'policy', 'contact', 'operations', 'other')", name="ck_business_memory_facts_category"),
        sa.CheckConstraint("length(scope) BETWEEN 1 AND 120", name="ck_business_memory_facts_scope"),
        sa.CheckConstraint("status IN ('pending_review', 'approved', 'rejected', 'superseded')", name="ck_business_memory_facts_status"),
        sa.CheckConstraint("source_type IN ('conversation', 'manual')", name="ck_business_memory_facts_source_type"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_business_memory_facts_confidence"),
        sa.CheckConstraint("expires_at > created_at", name="ck_business_memory_facts_expiry"),
        sa.CheckConstraint("valid_until IS NULL OR valid_until > valid_from", name="ck_business_memory_facts_validity"),
        sa.CheckConstraint("supersedes_fact_id IS NULL OR supersedes_fact_id <> id", name="ck_business_memory_facts_not_self_superseding"),
        sa.UniqueConstraint("id", "company_id", name="uq_business_memory_facts_id_company"),
        sa.ForeignKeyConstraint(["supersedes_fact_id", "company_id"], ["business_memory_facts.id", "business_memory_facts.company_id"], ondelete="RESTRICT", ondelete="CASCADE", name="fk_business_memory_facts_supersedes_company"),
        sa.CheckConstraint("(source_type = 'conversation' AND source_conversation_id IS NOT NULL) OR (source_type = 'manual' AND source_conversation_id IS NULL)", name="ck_business_memory_facts_source"),
    )
    op.create_index("ix_business_memory_facts_company_status", "business_memory_facts", ["company_id", "status", "expires_at"])
    op.create_index("ix_business_memory_facts_source_conversation", "business_memory_facts", ["source_conversation_id"])

    op.execute("ALTER TABLE conversation_summaries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_summaries FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE business_memory_facts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE business_memory_facts FORCE ROW LEVEL SECURITY")

    op.execute("""
        CREATE POLICY conversation_summaries_select_visible
        ON conversation_summaries FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND EXISTS (
                SELECT 1 FROM public.conversation_threads AS t
                WHERE t.id = conversation_summaries.conversation_id
                  AND t.company_id = conversation_summaries.company_id
            )
            AND (
                status = 'approved'
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS m
                    WHERE m.company_id = conversation_summaries.company_id
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
                )
            )
        )
    """)
    op.execute("""
        CREATE POLICY conversation_summaries_insert_member
        ON conversation_summaries FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND status = 'pending_review'
            AND json_array_length(source_message_ids) BETWEEN 1 AND 20
            AND EXISTS (
                SELECT 1 FROM public.conversation_threads AS t
                WHERE t.id = conversation_summaries.conversation_id
                  AND t.company_id = conversation_summaries.company_id
                  AND t.expires_at > now()
                  AND conversation_summaries.expires_at <= t.expires_at
            )
        )
    """)
    op.execute("""
        CREATE POLICY conversation_summaries_update_admin
        ON conversation_summaries FOR UPDATE
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = conversation_summaries.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND status IN ('approved', 'rejected')
            AND reviewed_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND reviewed_at IS NOT NULL
        )
    """)
    op.execute("""
        CREATE POLICY business_memory_facts_select_visible
        ON business_memory_facts FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND valid_from <= now()
            AND (valid_until IS NULL OR valid_until > now())
            AND EXISTS (
                SELECT 1 FROM public.memberships AS active_member
                WHERE active_member.company_id = business_memory_facts.company_id
                  AND active_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND active_member.is_active IS TRUE
            )
            AND (
                status = 'approved'
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS admin_member
                    WHERE admin_member.company_id = business_memory_facts.company_id
                      AND admin_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND admin_member.is_active IS TRUE
                      AND admin_member.role IN ('owner', 'admin')
                )
            )
        )
    """)
    op.execute("""
        CREATE POLICY business_memory_facts_insert_member
        ON business_memory_facts FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND status = 'pending_review'
            AND expires_at <= created_at + interval '365 days'
            AND (
                (source_type = 'manual' AND json_array_length(source_message_ids) = 0)
                OR (source_type = 'conversation' AND json_array_length(source_message_ids) BETWEEN 1 AND 20)
            )
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = business_memory_facts.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
            )
            AND (
                source_type = 'manual'
                OR EXISTS (
                    SELECT 1 FROM public.conversation_threads AS t
                    WHERE t.id = business_memory_facts.source_conversation_id
                      AND t.company_id = business_memory_facts.company_id
                      AND t.expires_at > now()
                      AND business_memory_facts.expires_at <= t.expires_at
                )
            )
        )
    """)
    op.execute("""
        CREATE POLICY business_memory_facts_update_admin
        ON business_memory_facts FOR UPDATE
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = business_memory_facts.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND status IN ('approved', 'rejected', 'superseded')
            AND reviewed_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND reviewed_at IS NOT NULL
        )
    """)

    op.execute("""
        CREATE FUNCTION public.enforce_memory_review_transition()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            IF (to_jsonb(NEW) - ARRAY['status', 'reviewed_by_user_id', 'reviewed_at'])
               IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['status', 'reviewed_by_user_id', 'reviewed_at']) THEN
                RAISE EXCEPTION 'Memory content and provenance are immutable';
            END IF;
            IF NOT (
                (OLD.status = 'pending_review' AND NEW.status IN ('approved', 'rejected'))
                OR (TG_TABLE_NAME = 'business_memory_facts' AND OLD.status = 'approved' AND NEW.status = 'superseded')
            ) THEN
                RAISE EXCEPTION 'Invalid memory review state transition';
            END IF;
            IF NEW.reviewed_by_user_id IS DISTINCT FROM nullif(current_setting('app.user_id', true), '')::uuid
               OR NEW.reviewed_at IS NULL THEN
                RAISE EXCEPTION 'Memory review requires the authenticated reviewer and timestamp';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER conversation_summaries_review_guard
        BEFORE UPDATE ON conversation_summaries
        FOR EACH ROW EXECUTE FUNCTION public.enforce_memory_review_transition()
    """)
    op.execute("""
        CREATE TRIGGER business_memory_facts_review_guard
        BEFORE UPDATE ON business_memory_facts
        FOR EACH ROW EXECUTE FUNCTION public.enforce_memory_review_transition()
    """)

    op.execute("""
        CREATE FUNCTION public.validate_memory_source_provenance()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $memory$
        DECLARE
            expected_count integer;
            found_count integer;
            max_sequence integer;
        BEGIN
            IF json_typeof(NEW.source_message_ids) IS DISTINCT FROM 'array' THEN
                RAISE EXCEPTION 'Memory source message IDs must be a JSON array';
            END IF;
            expected_count := json_array_length(NEW.source_message_ids);

            IF TG_TABLE_NAME = 'conversation_summaries' THEN
                IF expected_count < 1 OR expected_count > 20 THEN
                    RAISE EXCEPTION 'Conversation summaries require 1 to 20 source messages';
                END IF;
                SELECT count(*), max(cm.sequence_number)
                  INTO found_count, max_sequence
                  FROM public.conversation_messages AS cm
                 WHERE cm.company_id = NEW.company_id
                   AND cm.thread_id = NEW.conversation_id
                   AND cm.id::text IN (
                       SELECT value FROM json_array_elements_text(NEW.source_message_ids)
                   );
                IF found_count <> expected_count OR max_sequence <> NEW.source_through_sequence THEN
                    RAISE EXCEPTION 'Summary source messages do not match the cited conversation and sequence';
                END IF;
            ELSIF TG_TABLE_NAME = 'business_memory_facts' THEN
                IF NEW.source_type = 'manual' THEN
                    IF NEW.source_conversation_id IS NOT NULL OR expected_count <> 0 THEN
                        RAISE EXCEPTION 'Manual facts cannot claim conversation message provenance';
                    END IF;
                ELSIF NEW.source_type = 'conversation' THEN
                    IF NEW.source_conversation_id IS NULL OR expected_count < 1 OR expected_count > 20 THEN
                        RAISE EXCEPTION 'Conversation facts require 1 to 20 source messages';
                    END IF;
                    SELECT count(*)
                      INTO found_count
                      FROM public.conversation_messages AS cm
                     WHERE cm.company_id = NEW.company_id
                       AND cm.thread_id = NEW.source_conversation_id
                       AND cm.id::text IN (
                           SELECT value FROM json_array_elements_text(NEW.source_message_ids)
                       );
                    IF found_count <> expected_count THEN
                        RAISE EXCEPTION 'Fact source messages do not belong to the cited conversation';
                    END IF;
                ELSE
                    RAISE EXCEPTION 'Unsupported memory fact source type';
                END IF;
            END IF;
            RETURN NEW;
        END
        $memory$
    """)
    op.execute("""
        CREATE TRIGGER conversation_summaries_source_guard
        BEFORE INSERT ON conversation_summaries
        FOR EACH ROW EXECUTE FUNCTION public.validate_memory_source_provenance()
    """)
    op.execute("""
        CREATE TRIGGER business_memory_facts_source_guard
        BEFORE INSERT ON business_memory_facts
        FOR EACH ROW EXECUTE FUNCTION public.validate_memory_source_provenance()
    """)

    op.execute("REVOKE ALL ON TABLE conversation_summaries, business_memory_facts FROM PUBLIC")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE conversation_summaries, business_memory_facts TO vandal_app;
                GRANT UPDATE (status, reviewed_by_user_id, reviewed_at) ON TABLE conversation_summaries, business_memory_facts TO vandal_app;
            END IF;
        END
        $$
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE business_memory_facts NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_summaries NO FORCE ROW LEVEL SECURITY")
    has_memory = op.get_bind().execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM conversation_summaries) OR EXISTS (SELECT 1 FROM business_memory_facts)")
    ).scalar()
    if has_memory:
        raise RuntimeError("Cannot downgrade while business memory exists; export or purge it first.")
    op.execute("DROP TRIGGER IF EXISTS business_memory_facts_source_guard ON business_memory_facts")
    op.execute("DROP TRIGGER IF EXISTS conversation_summaries_source_guard ON conversation_summaries")
    op.execute("DROP FUNCTION IF EXISTS public.validate_memory_source_provenance()")
    op.execute("DROP TRIGGER IF EXISTS business_memory_facts_review_guard ON business_memory_facts")
    op.execute("DROP TRIGGER IF EXISTS conversation_summaries_review_guard ON conversation_summaries")
    op.execute("DROP FUNCTION IF EXISTS public.enforce_memory_review_transition()")
    op.execute("DROP POLICY IF EXISTS business_memory_facts_update_admin ON business_memory_facts")
    op.execute("DROP POLICY IF EXISTS business_memory_facts_insert_member ON business_memory_facts")
    op.execute("DROP POLICY IF EXISTS business_memory_facts_select_visible ON business_memory_facts")
    op.execute("DROP POLICY IF EXISTS conversation_summaries_update_admin ON conversation_summaries")
    op.execute("DROP POLICY IF EXISTS conversation_summaries_insert_member ON conversation_summaries")
    op.execute("DROP POLICY IF EXISTS conversation_summaries_select_visible ON conversation_summaries")
    op.execute("ALTER TABLE business_memory_facts DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_summaries DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_business_memory_facts_source_conversation", table_name="business_memory_facts")
    op.drop_index("ix_business_memory_facts_company_status", table_name="business_memory_facts")
    op.drop_table("business_memory_facts")
    op.drop_index("ix_conversation_summaries_company_status", table_name="conversation_summaries")
    op.drop_table("conversation_summaries")
