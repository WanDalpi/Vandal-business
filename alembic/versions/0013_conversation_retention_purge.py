"""Add secure conversation deletion and tenant-scoped retention purge."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0013_convo_retention_purge"
down_revision: Union[str, None] = "0012_business_memory"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The migration owner is the only role allowed to read/delete through these
    # policies. Application callers can only invoke the checked SECURITY DEFINER
    # functions below; they receive no table-level DELETE grants.
    op.execute("""
        CREATE POLICY memberships_retention_worker_select
        ON memberships FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY conversation_threads_retention_worker_select
        ON conversation_threads FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY conversation_threads_retention_worker_delete
        ON conversation_threads FOR DELETE USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY conversation_messages_retention_worker_select
        ON conversation_messages FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY conversation_messages_retention_worker_delete
        ON conversation_messages FOR DELETE USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY conversation_summaries_retention_worker_select
        ON conversation_summaries FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY conversation_summaries_retention_worker_delete
        ON conversation_summaries FOR DELETE USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY business_memory_facts_retention_worker_select
        ON business_memory_facts FOR SELECT USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)
    op.execute("""
        CREATE POLICY business_memory_facts_retention_worker_delete
        ON business_memory_facts FOR DELETE USING (
            current_user = 'vandal_migrator'
            AND company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
    """)

    op.execute("""
        CREATE FUNCTION public.delete_conversation(p_company_id uuid, p_thread_id uuid)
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
            deleted_summaries integer := 0;
            deleted_threads integer := 0;
            deleted_facts integer := 0;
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

            SELECT t.created_by_user_id INTO thread_creator_id
              FROM public.conversation_threads AS t
             WHERE t.id = p_thread_id AND t.company_id = p_company_id;
            IF thread_creator_id IS NULL THEN
                RETURN NULL;
            END IF;
            IF actor_role NOT IN ('owner', 'admin') AND thread_creator_id IS DISTINCT FROM actor_id THEN
                RETURN NULL;
            END IF;

            WITH RECURSIVE fact_chain(id) AS (
                SELECT f.id
                  FROM public.business_memory_facts AS f
                 WHERE f.company_id = p_company_id
                   AND f.source_conversation_id = p_thread_id
                UNION
                SELECT child.id
                  FROM public.business_memory_facts AS child
                  JOIN fact_chain AS parent ON child.supersedes_fact_id = parent.id
                 WHERE child.company_id = p_company_id
            )
            SELECT count(*) INTO deleted_facts FROM fact_chain;

            DELETE FROM public.business_memory_facts
             WHERE company_id = p_company_id
               AND source_conversation_id = p_thread_id;

            DELETE FROM public.conversation_summaries
             WHERE company_id = p_company_id
               AND conversation_id = p_thread_id;
            GET DIAGNOSTICS deleted_summaries = ROW_COUNT;

            DELETE FROM public.conversation_messages
             WHERE company_id = p_company_id
               AND thread_id = p_thread_id;
            GET DIAGNOSTICS deleted_messages = ROW_COUNT;

            DELETE FROM public.conversation_threads
             WHERE company_id = p_company_id
               AND id = p_thread_id;
            GET DIAGNOSTICS deleted_threads = ROW_COUNT;

            RETURN jsonb_build_object(
                'deleted', deleted_threads = 1,
                'threads_deleted', deleted_threads,
                'messages_deleted', deleted_messages,
                'summaries_deleted', deleted_summaries,
                'facts_deleted', deleted_facts
            );
        END
        $delete$
    """)

    op.execute("""
        CREATE FUNCTION public.purge_expired_conversations(p_company_id uuid, p_batch_size integer DEFAULT 100)
        RETURNS jsonb
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $purge$
        DECLARE
            actor_id uuid;
            actor_role text;
            item record;
            result jsonb;
            threads_deleted integer := 0;
            messages_deleted integer := 0;
            summaries_deleted integer := 0;
            facts_deleted integer := 0;
            expired_fact_count integer := 0;
            expired_summaries integer := 0;
            has_more boolean := false;
        BEGIN
            actor_id := nullif(current_setting('app.user_id', true), '')::uuid;
            IF actor_id IS NULL
               OR nullif(current_setting('app.company_id', true), '')::uuid IS DISTINCT FROM p_company_id
               OR p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 500 THEN
                RETURN NULL;
            END IF;

            SELECT m.role INTO actor_role
              FROM public.memberships AS m
             WHERE m.company_id = p_company_id
               AND m.user_id = actor_id
               AND m.is_active IS TRUE;
            IF actor_role IS NULL OR actor_role NOT IN ('owner', 'admin') THEN
                RETURN NULL;
            END IF;

            FOR item IN
                SELECT t.id
                  FROM public.conversation_threads AS t
                 WHERE t.company_id = p_company_id
                   AND t.expires_at <= now()
                 ORDER BY t.expires_at, t.id
                 LIMIT p_batch_size
            LOOP
                result := public.delete_conversation(p_company_id, item.id);
                IF result IS NOT NULL AND coalesce((result->>'deleted')::boolean, false) THEN
                    threads_deleted := threads_deleted + coalesce((result->>'threads_deleted')::integer, 0);
                    messages_deleted := messages_deleted + coalesce((result->>'messages_deleted')::integer, 0);
                    summaries_deleted := summaries_deleted + coalesce((result->>'summaries_deleted')::integer, 0);
                    facts_deleted := facts_deleted + coalesce((result->>'facts_deleted')::integer, 0);
                END IF;
            END LOOP;

            -- Bound each independent expiry queue. Conversation-linked rows are
            -- already removed with their expired thread above; this handles
            -- expired manual facts and summaries whose source thread remains.
            WITH RECURSIVE expired_fact_chain(id) AS (
                SELECT f.id
                  FROM public.business_memory_facts AS f
                 WHERE f.company_id = p_company_id
                   AND f.id IN (
                       SELECT root.id
                         FROM public.business_memory_facts AS root
                        WHERE root.company_id = p_company_id
                          AND root.expires_at <= now()
                        ORDER BY root.expires_at, root.id
                        LIMIT p_batch_size
                   )
                UNION
                SELECT child.id
                  FROM public.business_memory_facts AS child
                  JOIN expired_fact_chain AS parent ON child.supersedes_fact_id = parent.id
                 WHERE child.company_id = p_company_id
            )
            SELECT count(*) INTO expired_fact_count FROM expired_fact_chain;

            DELETE FROM public.business_memory_facts
             WHERE company_id = p_company_id
               AND id IN (
                   SELECT root.id
                     FROM public.business_memory_facts AS root
                    WHERE root.company_id = p_company_id
                      AND root.expires_at <= now()
                    ORDER BY root.expires_at, root.id
                    LIMIT p_batch_size
               );
            facts_deleted := facts_deleted + expired_fact_count;

            DELETE FROM public.conversation_summaries
             WHERE id IN (
                 SELECT summary.id
                   FROM public.conversation_summaries AS summary
                  WHERE summary.company_id = p_company_id
                    AND summary.expires_at <= now()
                  ORDER BY summary.expires_at, summary.id
                  LIMIT p_batch_size
             );
            GET DIAGNOSTICS expired_summaries = ROW_COUNT;
            summaries_deleted := summaries_deleted + expired_summaries;

            SELECT EXISTS (
                SELECT 1 FROM public.conversation_threads AS t
                 WHERE t.company_id = p_company_id AND t.expires_at <= now()
            ) OR EXISTS (
                SELECT 1 FROM public.business_memory_facts AS f
                 WHERE f.company_id = p_company_id AND f.expires_at <= now()
            ) OR EXISTS (
                SELECT 1 FROM public.conversation_summaries AS s
                 WHERE s.company_id = p_company_id AND s.expires_at <= now()
            )
            INTO has_more;

            RETURN jsonb_build_object(
                'threads_deleted', threads_deleted,
                'messages_deleted', messages_deleted,
                'summaries_deleted', summaries_deleted,
                'facts_deleted', facts_deleted,
                'has_more', has_more
            );
        END
        $purge$
    """)

    op.execute("""
        DO $grant$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                REVOKE DELETE ON public.conversation_threads FROM vandal_app;
                REVOKE DELETE ON public.conversation_messages FROM vandal_app;
                REVOKE DELETE ON public.conversation_summaries FROM vandal_app;
                REVOKE DELETE ON public.business_memory_facts FROM vandal_app;
            END IF;
        END
        $grant$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.delete_conversation(uuid, uuid) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION public.purge_expired_conversations(uuid, integer) FROM PUBLIC")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT EXECUTE ON FUNCTION public.delete_conversation(uuid, uuid) TO vandal_app;
                GRANT EXECUTE ON FUNCTION public.purge_expired_conversations(uuid, integer) TO vandal_app;
            END IF;
        END
        $$
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS public.purge_expired_conversations(uuid, integer)")
    op.execute("DROP FUNCTION IF EXISTS public.delete_conversation(uuid, uuid)")
    op.execute("DROP POLICY IF EXISTS business_memory_facts_retention_worker_delete ON business_memory_facts")
    op.execute("DROP POLICY IF EXISTS business_memory_facts_retention_worker_select ON business_memory_facts")
    op.execute("DROP POLICY IF EXISTS conversation_summaries_retention_worker_delete ON conversation_summaries")
    op.execute("DROP POLICY IF EXISTS conversation_summaries_retention_worker_select ON conversation_summaries")
    op.execute("DROP POLICY IF EXISTS conversation_messages_retention_worker_delete ON conversation_messages")
    op.execute("DROP POLICY IF EXISTS conversation_messages_retention_worker_select ON conversation_messages")
    op.execute("DROP POLICY IF EXISTS conversation_threads_retention_worker_delete ON conversation_threads")
    op.execute("DROP POLICY IF EXISTS conversation_threads_retention_worker_select ON conversation_threads")
    op.execute("DROP POLICY IF EXISTS memberships_retention_worker_select ON memberships")
