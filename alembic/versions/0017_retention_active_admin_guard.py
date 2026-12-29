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
    pass
