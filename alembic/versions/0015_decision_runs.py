"""Persist tenant-scoped advisory decision runs and operator reviews."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0015_decision_runs"
down_revision: Union[str, None] = "0014_scheduled_retention_worker"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "decision_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("task_type", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("procedure_code", sa.String(120), nullable=False),
        sa.Column("plan_data", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("quality_data", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_review"),
        sa.Column("operator_decision", sa.String(1000), nullable=True),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending_review', 'approved', 'rejected', 'needs_info')", name="ck_decision_runs_status"),
        sa.CheckConstraint("task_type IN ('complaint', 'inquiry', 'order', 'document', 'employee_issue', 'appointment', 'other')", name="ck_decision_runs_task_type"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_decision_runs_confidence"),
        sa.CheckConstraint("length(procedure_code) BETWEEN 1 AND 120", name="ck_decision_runs_procedure"),
        sa.CheckConstraint("operator_decision IS NULL OR length(operator_decision) <= 1000", name="ck_decision_runs_operator_decision"),
        sa.CheckConstraint("expires_at > created_at", name="ck_decision_runs_expiry"),
    )
    op.create_index("ix_decision_runs_company_status_created", "decision_runs", ["company_id", "status", "created_at"])
    op.create_index("ix_decision_runs_creator_created", "decision_runs", ["created_by_user_id", "created_at"])
    op.execute("ALTER TABLE decision_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE decision_runs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY decision_runs_select_visible
        ON decision_runs FOR SELECT USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND expires_at > now()
            AND EXISTS (
                SELECT 1 FROM public.memberships AS active_member
                WHERE active_member.company_id = decision_runs.company_id
                  AND active_member.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND active_member.is_active IS TRUE
            )
            AND (
                created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                OR EXISTS (
                    SELECT 1 FROM public.memberships AS m
                    WHERE m.company_id = decision_runs.company_id
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
                )
            )
        )
    """)
    op.execute("""
        CREATE POLICY decision_runs_insert_member
        ON decision_runs FOR INSERT WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND created_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND status = 'pending_review'
            AND reviewed_by_user_id IS NULL
            AND reviewed_at IS NULL
            AND expires_at > now()
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = decision_runs.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
            )
        )
    """)
    op.execute("""
        CREATE POLICY decision_runs_update_admin
        ON decision_runs FOR UPDATE USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM public.memberships AS m
                WHERE m.company_id = decision_runs.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE AND m.role IN ('owner', 'admin')
            )
        ) WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND status IN ('approved', 'rejected', 'needs_info')
            AND reviewed_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND reviewed_at IS NOT NULL
        )
    """)
    op.execute("REVOKE ALL ON TABLE decision_runs FROM PUBLIC")
    op.execute("""
        DO $grant$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE decision_runs TO vandal_app;
                GRANT UPDATE (status, operator_decision, reviewed_by_user_id, reviewed_at, updated_at)
                    ON TABLE decision_runs TO vandal_app;
            END IF;
        END
        $grant$
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS decision_runs_update_admin ON decision_runs")
    op.execute("DROP POLICY IF EXISTS decision_runs_insert_member ON decision_runs")
    op.execute("DROP POLICY IF EXISTS decision_runs_select_visible ON decision_runs")
    op.execute("ALTER TABLE decision_runs NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE decision_runs DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_decision_runs_creator_created", table_name="decision_runs")
    op.drop_index("ix_decision_runs_company_status_created", table_name="decision_runs")
    op.drop_table("decision_runs")
