"""Add trusted operator account lifecycle controls.

Revision ID: 0006_operator_account_lifecycle
Revises: 0005_user_rls
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006_operator_account_lifecycle"
down_revision: Union[str, None] = "0005_user_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_valid_after", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "operator_audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "target_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("actor_db_role", sa.String(length=63), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("previous_status", sa.String(length=16), nullable=False),
        sa.Column("new_status", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "action IN ('account.disabled', 'account.enabled')",
            name="ck_operator_audit_action",
        ),
        sa.CheckConstraint(
            "reason_code IN ('security_review', 'user_request', 'policy_violation', 'account_recovery', 'other')",
            name="ck_operator_audit_reason_code",
        ),
        sa.CheckConstraint("length(reason) <= 500", name="ck_operator_audit_reason_length"),
    )
    op.create_index(
        "ix_operator_audit_events_target_user_id",
        "operator_audit_events",
        ["target_user_id"],
    )
    op.create_index(
        "ix_operator_audit_events_occurred_at",
        "operator_audit_events",
        ["occurred_at"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_user_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF ROW(NEW.id, NEW.issuer, NEW.subject, NEW.display_name, NEW.created_at)
               IS DISTINCT FROM
               ROW(OLD.id, OLD.issuer, OLD.subject, OLD.display_name, OLD.created_at) THEN
                RAISE EXCEPTION 'User identity is immutable to the runtime role'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF ROW(NEW.status, NEW.token_valid_after)
               IS DISTINCT FROM
               ROW(OLD.status, OLD.token_valid_after) THEN
                IF session_user <> 'vandal_operator' OR current_user <> 'vandal_operator' THEN
                    RAISE EXCEPTION 'Account status changes require the trusted operator role'
                        USING ERRCODE = 'check_violation';
                END IF;
                IF NEW.status IS NOT DISTINCT FROM OLD.status THEN
                    RAISE EXCEPTION 'Token validity cutoff can change only with an account status transition'
                        USING ERRCODE = 'check_violation';
                END IF;
                IF (
                    NEW.token_valid_after IS NULL
                    OR (
                        OLD.token_valid_after IS NOT NULL
                        AND NEW.token_valid_after <= OLD.token_valid_after
                    )
                ) THEN
                    RAISE EXCEPTION 'Account status changes must advance the token validity cutoff'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE FUNCTION prevent_operator_audit_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'Operator audit events are append-only'
                USING ERRCODE = 'check_violation';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION record_operator_account_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            reason_code_value text;
            reason_value text;
        BEGIN
            reason_code_value := nullif(current_setting('app.operator_reason_code', true), '');
            reason_value := coalesce(current_setting('app.operator_reason', true), '');
            IF reason_code_value IS NULL THEN
                RAISE EXCEPTION 'Operator reason code is required for account status changes'
                    USING ERRCODE = 'check_violation';
            END IF;
            INSERT INTO public.operator_audit_events (
                id, target_user_id, actor_db_role, action,
                previous_status, new_status, reason_code, reason, occurred_at
            ) VALUES (
                gen_random_uuid(), NEW.id, session_user,
                CASE WHEN NEW.status = 'disabled' THEN 'account.disabled' ELSE 'account.enabled' END,
                OLD.status, NEW.status, reason_code_value, reason_value, now()
            );
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER users_account_change_audit
        AFTER UPDATE OF status ON users
        FOR EACH ROW
        WHEN (OLD.status IS DISTINCT FROM NEW.status)
        EXECUTE FUNCTION record_operator_account_change()
        """
    )
    op.execute(
        """
        CREATE TRIGGER operator_audit_events_append_only
        BEFORE UPDATE OR DELETE ON operator_audit_events
        FOR EACH ROW EXECUTE FUNCTION prevent_operator_audit_mutation()
        """
    )
    op.execute("REVOKE ALL ON TABLE operator_audit_events FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                REVOKE ALL ON TABLE operator_audit_events FROM vandal_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_operator') THEN
                REVOKE ALL PRIVILEGES ON TABLE operator_audit_events FROM vandal_operator;
                REVOKE ALL PRIVILEGES ON TABLE users FROM vandal_operator;
                REVOKE ALL PRIVILEGES (id, issuer, subject, email, display_name, status, created_at, updated_at, token_valid_after)
                    ON TABLE users FROM vandal_operator;
                GRANT SELECT ON TABLE operator_audit_events TO vandal_operator;
                GRANT SELECT (id, status) ON TABLE users TO vandal_operator;
                GRANT UPDATE (status, token_valid_after) ON TABLE users TO vandal_operator;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS users_account_change_audit ON users")
    op.execute("DROP FUNCTION IF EXISTS record_operator_account_change()")
    op.execute("DROP TRIGGER IF EXISTS operator_audit_events_append_only ON operator_audit_events")
    op.execute("DROP FUNCTION IF EXISTS prevent_operator_audit_mutation()")
    op.execute(
        """
        DO $do$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_operator') THEN
                REVOKE UPDATE (status, token_valid_after) ON TABLE users FROM vandal_operator;
                REVOKE SELECT (id, status) ON TABLE users FROM vandal_operator;
            END IF;
        END
        $do$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_user_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF ROW(NEW.id, NEW.issuer, NEW.subject, NEW.status, NEW.display_name, NEW.created_at)
               IS DISTINCT FROM
               ROW(OLD.id, OLD.issuer, OLD.subject, OLD.status, OLD.display_name, OLD.created_at) THEN
                RAISE EXCEPTION 'User identity and account status are immutable to the runtime role'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.drop_index("ix_operator_audit_events_occurred_at", table_name="operator_audit_events")
    op.drop_index("ix_operator_audit_events_target_user_id", table_name="operator_audit_events")
    op.drop_table("operator_audit_events")
    op.drop_column("users", "token_valid_after")
