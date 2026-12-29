"""Harden scheduled retention against inactive or disabled tenant owners.

Revision ID: 0017_retention_active_admin_guard
Revises: 0016_vandal_connect
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0017_retention_active_admin_guard"
down_revision: Union[str, None] = "0016_vandal_connect"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # FORCE RLS on users normally exposes only the current authenticated user.
    # This narrowly scoped policy lets only the SECURITY DEFINER owner inspect
    # account status while the worker's private transaction flag is enabled.
    op.execute("""
        CREATE POLICY users_retention_worker_identity_select
        ON public.users FOR SELECT
        USING (
            current_user = 'vandal_migrator'
            AND current_setting('app.retention_worker', true) = 'true'
        )
    """)
    # A company is eligible only when it has an active owner/admin membership
    # AND that identity is still active. A disabled identity must never be
    # selected as the actor authorizing tenant retention.
    op.execute("""
        CREATE OR REPLACE FUNCTION public.run_scheduled_conversation_retention(
            p_batch_size integer DEFAULT 100
        )
        RETURNS jsonb
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $worker$
        DECLARE
            item record;
            result jsonb;
            companies_processed integer := 0;
            companies_without_admin integer := 0;
            threads_deleted integer := 0;
            messages_deleted integer := 0;
            summaries_deleted integer := 0;
            facts_deleted integer := 0;
            has_more_total boolean := false;
            dependency_guard boolean := false;
            companies_skipped_dependency_guard integer := 0;
        BEGIN
            IF session_user <> 'vandal_retention_worker' THEN
                RAISE EXCEPTION 'scheduled retention worker role required'
                    USING ERRCODE = 'insufficient_privilege';
            END IF;
            IF p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 500 THEN
                RAISE EXCEPTION 'invalid retention batch size'
                    USING ERRCODE = 'check_violation';
            END IF;

            PERFORM set_config('app.retention_worker', 'true', true);

            FOR item IN
                SELECT tenant.company_id,
                       (
                           SELECT candidate.user_id
                             FROM public.memberships AS candidate
                             JOIN public.users AS identity
                               ON identity.id = candidate.user_id
                            WHERE candidate.company_id = tenant.company_id
                              AND candidate.is_active IS TRUE
                              AND candidate.role IN ('owner', 'admin')
                              AND identity.status = 'active'
                            ORDER BY CASE candidate.role WHEN 'owner' THEN 0 ELSE 1 END,
                                     candidate.created_at,
                                     candidate.user_id
                            LIMIT 1
                       ) AS actor_id
                  FROM (
                      SELECT DISTINCT company_id
                        FROM public.memberships
                  ) AS tenant
                 ORDER BY tenant.company_id
            LOOP
                IF item.actor_id IS NULL THEN
                    companies_without_admin := companies_without_admin + 1;
                    has_more_total := true;
                    CONTINUE;
                END IF;

                PERFORM set_config('app.company_id', item.company_id::text, true);
                PERFORM set_config('app.user_id', item.actor_id::text, true);

                -- The existing purge helper removes a thread's dependent rows
                -- and cascades superseded facts. Do not enter it if any such
                -- dependent row is still inside its own retention window.
                WITH RECURSIVE expired_thread_fact_descendants(fact_id) AS (
                    SELECT f.id
                      FROM public.business_memory_facts AS f
                      JOIN public.conversation_threads AS t
                        ON t.id = f.source_conversation_id
                       AND t.company_id = f.company_id
                     WHERE t.company_id = item.company_id
                       AND t.expires_at <= now()
                    UNION
                    SELECT child.id
                      FROM public.business_memory_facts AS child
                      JOIN expired_thread_fact_descendants AS parent
                        ON child.supersedes_fact_id = parent.fact_id
                     WHERE child.company_id = item.company_id
                ),
                expired_fact_descendants(fact_id) AS (
                    SELECT f.id
                      FROM public.business_memory_facts AS f
                     WHERE f.company_id = item.company_id
                       AND f.expires_at <= now()
                    UNION
                    SELECT child.id
                      FROM public.business_memory_facts AS child
                      JOIN expired_fact_descendants AS parent
                        ON child.supersedes_fact_id = parent.fact_id
                     WHERE child.company_id = item.company_id
                )
                SELECT
                    EXISTS (
                        SELECT 1
                          FROM public.conversation_threads AS t
                          JOIN public.conversation_summaries AS s
                            ON s.conversation_id = t.id
                           AND s.company_id = t.company_id
                         WHERE t.company_id = item.company_id
                           AND t.expires_at <= now()
                           AND s.expires_at > now()
                    )
                    OR EXISTS (
                        SELECT 1
                          FROM expired_thread_fact_descendants AS d
                          JOIN public.business_memory_facts AS f ON f.id = d.fact_id
                         WHERE f.expires_at > now()
                    )
                    OR EXISTS (
                        SELECT 1
                          FROM expired_fact_descendants AS d
                          JOIN public.business_memory_facts AS f ON f.id = d.fact_id
                         WHERE f.expires_at > now()
                    )
                  INTO dependency_guard;

                IF dependency_guard THEN
                    companies_skipped_dependency_guard := companies_skipped_dependency_guard + 1;
                    has_more_total := true;
                    CONTINUE;
                END IF;

                result := public.purge_expired_conversations(item.company_id, p_batch_size);
                IF result IS NULL THEN
                    RAISE EXCEPTION 'tenant retention authorization failed'
                        USING ERRCODE = 'insufficient_privilege';
                END IF;

                INSERT INTO public.retention_worker_audit (
                    company_id, threads_deleted, messages_deleted,
                    summaries_deleted, facts_deleted, has_more
                ) VALUES (
                    item.company_id,
                    coalesce((result->>'threads_deleted')::integer, 0),
                    coalesce((result->>'messages_deleted')::integer, 0),
                    coalesce((result->>'summaries_deleted')::integer, 0),
                    coalesce((result->>'facts_deleted')::integer, 0),
                    coalesce((result->>'has_more')::boolean, false)
                );

                companies_processed := companies_processed + 1;
                threads_deleted := threads_deleted + coalesce((result->>'threads_deleted')::integer, 0);
                messages_deleted := messages_deleted + coalesce((result->>'messages_deleted')::integer, 0);
                summaries_deleted := summaries_deleted + coalesce((result->>'summaries_deleted')::integer, 0);
                facts_deleted := facts_deleted + coalesce((result->>'facts_deleted')::integer, 0);
                has_more_total := has_more_total OR coalesce((result->>'has_more')::boolean, false);
            END LOOP;

            RETURN jsonb_build_object(
                'companies_processed', companies_processed,
                'companies_without_active_owner_or_admin', companies_without_admin,
                'companies_skipped_dependency_guard', companies_skipped_dependency_guard,
                'threads_deleted', threads_deleted,
                'messages_deleted', messages_deleted,
                'summaries_deleted', summaries_deleted,
                'facts_deleted', facts_deleted,
                'has_more', has_more_total
            );
        END
        $worker$
    """)

    # Reassert the narrow privilege boundary. The worker must not be able to
    # read/write tenant tables, audit rows, or sequences directly.
    op.execute("""
        REVOKE ALL ON FUNCTION public.run_scheduled_conversation_retention(integer) FROM PUBLIC
    """)
    op.execute("""
        DO $privileges$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_retention_worker') THEN
                REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM vandal_retention_worker;
                REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM vandal_retention_worker;
                REVOKE ALL PRIVILEGES ON ALL FUNCTIONS IN SCHEMA public FROM vandal_retention_worker;
                GRANT EXECUTE ON FUNCTION public.run_scheduled_conversation_retention(integer)
                    TO vandal_retention_worker;
            END IF;
        END
        $privileges$
    """)


def downgrade() -> None:
    # Keep the hardened function in place on downgrade. Reverting the active
    # identity guard would weaken a security boundary and is intentionally
    # unsupported.
    op.execute("DROP POLICY IF EXISTS users_retention_worker_identity_select ON public.users")
