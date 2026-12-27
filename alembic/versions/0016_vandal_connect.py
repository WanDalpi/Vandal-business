"""Add tenant-scoped OAuth integration registry and encrypted credential storage.

Revision ID: 0016_vandal_connect
Revises: 0015_decision_runs
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0016_vandal_connect"
down_revision: Union[str, None] = "0015_decision_runs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "integration_connections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("provider_account_id", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(320), nullable=False),
        sa.Column("granted_scopes", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="connected"),
        sa.Column("authorized_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("id", "company_id", name="uq_integration_connections_id_company"),
        sa.UniqueConstraint("company_id", "provider", "provider_account_id", name="uq_integration_connections_company_provider_account"),
        sa.CheckConstraint("provider IN ('google', 'microsoft')", name="ck_integration_connections_provider"),
        sa.CheckConstraint("status IN ('connected', 'disconnected', 'error')", name="ck_integration_connections_status"),
    )
    op.create_index("ix_integration_connections_company_status", "integration_connections", ["company_id", "status"])

    op.create_table(
        "integration_credentials",
        sa.Column("connection_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("encrypted_access_token", sa.LargeBinary(), nullable=False),
        sa.Column("encrypted_refresh_token", sa.LargeBinary(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("key_version", sa.String(8), nullable=False, server_default="v1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("connection_id", name="pk_integration_credentials"),
        sa.ForeignKeyConstraint(
            ["connection_id", "company_id"],
            ["integration_connections.id", "integration_connections.company_id"],
            ondelete="CASCADE",
            name="fk_integration_credentials_connection_company",
        ),
        sa.CheckConstraint("key_version = 'v1'", name="ck_integration_credentials_key_version"),
    )

    op.create_table(
        "integration_oauth_transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("encrypted_code_verifier", sa.LargeBinary(), nullable=False),
        sa.Column("redirect_uri", sa.String(1000), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("state_hash", name="uq_integration_oauth_transactions_state_hash"),
        sa.CheckConstraint("provider IN ('google', 'microsoft')", name="ck_integration_oauth_transactions_provider"),
        sa.CheckConstraint("length(state_hash) = 64", name="ck_integration_oauth_transactions_state_hash"),
        sa.CheckConstraint("expires_at > created_at", name="ck_integration_oauth_transactions_expiry"),
        sa.CheckConstraint("consumed_at IS NULL OR consumed_at >= created_at", name="ck_integration_oauth_transactions_consumed"),
    )
    op.create_index("ix_integration_oauth_transactions_expiry", "integration_oauth_transactions", ["expires_at"])

    for table in ("integration_connections", "integration_credentials", "integration_oauth_transactions"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM PUBLIC")

    op.execute("""
        CREATE POLICY integration_connections_select_member ON public.integration_connections
        FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_connections.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
            )
        )
    """)
    op.execute("""
        CREATE POLICY integration_connections_insert_admin ON public.integration_connections
        FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND authorized_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_connections.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)
    op.execute("""
        CREATE POLICY integration_connections_update_admin ON public.integration_connections
        FOR UPDATE USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_connections.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        ) WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_connections.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)
    op.execute("""
        CREATE POLICY integration_connections_delete_admin ON public.integration_connections
        FOR DELETE USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_connections.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)

    # Credentials are available only inside the authenticated tenant context.
    # No HTTP response schema exposes either ciphertext or plaintext token.
    op.execute("""
        CREATE POLICY integration_credentials_tenant ON public.integration_credentials
        FOR ALL USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_credentials.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        ) WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_credentials.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)

    op.execute("""
        CREATE POLICY integration_oauth_transactions_insert_admin
        ON public.integration_oauth_transactions FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND expires_at > now()
            AND EXISTS (
                SELECT 1 FROM public.memberships m
                WHERE m.company_id = integration_oauth_transactions.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        )
    """)
    op.execute("""
        CREATE POLICY integration_oauth_transactions_select_callback
        ON public.integration_oauth_transactions FOR SELECT USING (
            state_hash = current_setting('app.integration_oauth_state_hash', true)
            AND consumed_at IS NULL AND expires_at > now()
        )
    """)
    op.execute("""
        CREATE POLICY integration_oauth_transactions_update_callback
        ON public.integration_oauth_transactions FOR UPDATE USING (
            state_hash = current_setting('app.integration_oauth_state_hash', true)
            AND consumed_at IS NULL AND expires_at > now()
        ) WITH CHECK (
            state_hash = current_setting('app.integration_oauth_state_hash', true)
            AND consumed_at IS NOT NULL
        )
    """)

    op.execute("""
        DO $grant$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.integration_connections TO vandal_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.integration_credentials TO vandal_app;
                GRANT SELECT, INSERT ON TABLE public.integration_oauth_transactions TO vandal_app;
                GRANT UPDATE (consumed_at) ON TABLE public.integration_oauth_transactions TO vandal_app;
            END IF;
        END
        $grant$
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS integration_oauth_transactions_update_callback ON public.integration_oauth_transactions")
    op.execute("DROP POLICY IF EXISTS integration_oauth_transactions_select_callback ON public.integration_oauth_transactions")
    op.execute("DROP POLICY IF EXISTS integration_oauth_transactions_insert_admin ON public.integration_oauth_transactions")
    op.execute("DROP POLICY IF EXISTS integration_credentials_tenant ON public.integration_credentials")
    op.execute("DROP POLICY IF EXISTS integration_connections_delete_admin ON public.integration_connections")
    op.execute("DROP POLICY IF EXISTS integration_connections_update_admin ON public.integration_connections")
    op.execute("DROP POLICY IF EXISTS integration_connections_insert_admin ON public.integration_connections")
    op.execute("DROP POLICY IF EXISTS integration_connections_select_member ON public.integration_connections")
    for table in ("integration_oauth_transactions", "integration_credentials", "integration_connections"):
        op.execute(f"ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_integration_oauth_transactions_expiry", table_name="integration_oauth_transactions")
    op.drop_table("integration_oauth_transactions")
    op.drop_table("integration_credentials")
    op.drop_index("ix_integration_connections_company_status", table_name="integration_connections")
    op.drop_table("integration_connections")
