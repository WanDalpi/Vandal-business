"""Add a least-privilege scheduled retention worker.

Revision ID: 0014_scheduled_retention_worker
Revises: 0013_convo_retention_purge
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0014_scheduled_retention_worker"
down_revision: Union[str, None] = "0013_convo_retention_purge"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Only the migration-owned SECURITY DEFINER function can activate this
    # policy. The dedicated login role receives EXECUTE only, never table access.
    op.execute("""
        CREATE POLICY memberships_retention_worker_enumerate
        ON public.memberships FOR SELECT
        USING (
            current_user = 'vandal_migrator'
            AND current_setting('app.retention_worker', true) = 'true'
        )
    """)
    op.execute("""
        CREATE TABLE public.retention_worker_audit (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            company_id uuid NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT now(),
            threads_deleted integer NOT NULL CHECK (threads_deleted >= 0),
            messages_deleted integer NOT NULL CHECK (messages_deleted >= 0),
            summaries_deleted integer NOT NULL CHECK (summaries_deleted >= 0),
            facts_deleted integer NOT NULL CHECK (facts_deleted >= 0),
            has_more boolean NOT NULL
        )
    """)
    op.execute("REVOKE ALL ON TABLE public.retention_worker_audit FROM PUBLIC")
    op.execute("""
        DO $revoke$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                REVOKE ALL ON TABLE public.retention_worker_audit FROM vandal_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_retention_worker') THEN
                REVOKE ALL ON TABLE public.retention_worker_audit FROM vandal_retention_worker;
            END IF;
        END
        $revoke$
    """)
    op.execute("""
        CREATE FUNCTION public.run_scheduled_conversation_retention(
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
                SELECT memberships.company_id,
                       (
                           SELECT candidate.user_id
                             FROM public.memberships AS candidate
                            WHERE candidate.company_id = memberships.company_id
                              AND candidate.is_active IS TRUE
                              AND candidate.role IN ('owner', 'admin')
                            ORDER BY CASE candidate.role WHEN 'owner' THEN 0 ELSE 1 END,
                                     candidate.created_at,
                                     candidate.user_id
                            LIMIT 1
                       ) AS actor_id
                  FROM public.memberships
                 WHERE memberships.is_active IS TRUE
                 GROUP BY memberships.company_id
                 ORDER BY memberships.company_id
            LOOP
                IF item.actor_id IS NULL THEN
                    companies_without_admin := companies_without_admin + 1;
                    has_more_total := true;
                    CONTINUE;
                END IF;

                PERFORM set_config('app.company_id', item.company_id::text, true);
                PERFORM set_config('app.user_id', item.actor_id::text, true);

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
                'threads_deleted', threads_deleted,
                'messages_deleted', messages_deleted,
                'summaries_deleted', summaries_deleted,
                'facts_deleted', facts_deleted,
                'has_more', has_more_total
            );
        END
        $worker$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION public.run_scheduled_conversation_retention(integer) FROM PUBLIC
    """)
    op.execute("""
        DO $grant$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_retention_worker') THEN
                GRANT EXECUTE ON FUNCTION public.run_scheduled_conversation_retention(integer)
                    TO vandal_retention_worker;
            END IF;
        END
        $grant$
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS public.run_scheduled_conversation_retention(integer)")
    op.execute("DROP TABLE IF EXISTS public.retention_worker_audit")
    op.execute("DROP POLICY IF EXISTS memberships_retention_worker_enumerate ON public.memberships")
