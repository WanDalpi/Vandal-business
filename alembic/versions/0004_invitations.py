"""Add secure, tenant-scoped invitations.

Revision ID: 0004_invitations
Revises: 0003_audit_events
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_invitations"
down_revision: Union[str, None] = "0003_audit_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("accepted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("invited_email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        sa.CheckConstraint("role IN ('admin', 'employee')", name="ck_invitations_role"),
        sa.CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL",
            name="ck_invitations_not_accepted_and_revoked",
        ),
        sa.CheckConstraint(
            "(accepted_at IS NULL) = (accepted_by_user_id IS NULL)",
            name="ck_invitations_acceptance_actor_consistency",
        ),
        sa.CheckConstraint("invited_email = lower(invited_email)", name="ck_invitations_email_lowercase"),
        sa.CheckConstraint("length(token_hash) = 64", name="ck_invitations_token_hash_length"),
    )
    op.create_index("ix_invitations_company_id", "invitations", ["company_id"])
    op.create_index("ix_invitations_invited_by_user_id", "invitations", ["invited_by_user_id"])
    op.create_index("ix_invitations_invited_email", "invitations", ["invited_email"])
    op.create_index("ix_invitations_expires_at", "invitations", ["expires_at"])

    op.execute("ALTER TABLE invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitations FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY invitations_select_tenant ON invitations
        FOR SELECT
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            OR invited_email = lower(nullif(current_setting('app.invited_email', true), ''))
        )
        """
    )
    op.execute(
        """
        CREATE POLICY invitations_insert_tenant ON invitations
        FOR INSERT
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND invited_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM memberships AS m
                WHERE m.company_id = invitations.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
            AND (
                invitations.role = 'employee'
                OR EXISTS (
                    SELECT 1 FROM memberships AS owner_membership
                    WHERE owner_membership.company_id = invitations.company_id
                      AND owner_membership.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND owner_membership.is_active IS TRUE
                      AND owner_membership.role = 'owner'
                )
            )
        )
        """
    )

    op.execute(
        """
        CREATE FUNCTION prevent_invitation_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        AS '
        BEGIN
            IF ROW(
                NEW.id, NEW.company_id, NEW.invited_by_user_id, NEW.invited_email,
                NEW.role, NEW.token_hash, NEW.expires_at, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.company_id, OLD.invited_by_user_id, OLD.invited_email,
                OLD.role, OLD.token_hash, OLD.expires_at, OLD.created_at
            ) THEN
                RAISE EXCEPTION ''Invitation identity fields are immutable''
                    USING ERRCODE = ''check_violation'';
            END IF;
            IF OLD.accepted_at IS NOT NULL OR OLD.revoked_at IS NOT NULL THEN
                IF ROW(NEW.accepted_at, NEW.accepted_by_user_id, NEW.revoked_at)
                    IS DISTINCT FROM ROW(OLD.accepted_at, OLD.accepted_by_user_id, OLD.revoked_at) THEN
                    RAISE EXCEPTION ''Invitation terminal state is immutable''
                        USING ERRCODE = ''check_violation'';
                END IF;
            END IF;
            RETURN NEW;
        END;
        '
        """
    )
    op.execute(
        """
        CREATE TRIGGER invitations_immutable_fields
        BEFORE UPDATE ON invitations
        FOR EACH ROW
        EXECUTE FUNCTION prevent_invitation_identity_changes()
        """
    )

    op.execute(
        """
        CREATE POLICY invitations_update_tenant ON invitations
        FOR UPDATE
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND accepted_at IS NULL
            AND revoked_at IS NULL
            AND (
                invited_email = lower(nullif(current_setting('app.invited_email', true), ''))
                OR EXISTS (
                    SELECT 1 FROM memberships AS m
                    WHERE m.company_id = invitations.company_id
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE
                      AND m.role IN ('owner', 'admin')
                )
            )
        )
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND (
                (
                    accepted_at IS NULL AND revoked_at IS NULL
                    AND (
                        invited_email = lower(nullif(current_setting('app.invited_email', true), ''))
                        OR EXISTS (
                    SELECT 1 FROM memberships AS m
                    WHERE m.company_id = invitations.company_id
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE
                      AND m.role IN ('owner', 'admin')
                )
                    )
                )
                OR (
                    accepted_at IS NOT NULL
                    AND accepted_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                    AND revoked_at IS NULL
                    AND EXISTS (
                        SELECT 1 FROM users AS u
                        WHERE u.id = invitations.accepted_by_user_id
                          AND lower(u.email) = invitations.invited_email
                    )
                )
                OR (
                    revoked_at IS NOT NULL
                    AND accepted_at IS NULL
                    AND EXISTS (
                        SELECT 1 FROM memberships AS m
                        WHERE m.company_id = invitations.company_id
                          AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                          AND m.is_active IS TRUE
                          AND m.role IN ('owner', 'admin')
                    )
                    AND (
                        invitations.role = 'employee'
                        OR EXISTS (
                            SELECT 1 FROM memberships AS owner_membership
                            WHERE owner_membership.company_id = invitations.company_id
                              AND owner_membership.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                              AND owner_membership.is_active IS TRUE
                              AND owner_membership.role = 'owner'
                        )
                    )
                )
            )
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS invitations_immutable_fields ON invitations")
    op.execute("DROP FUNCTION IF EXISTS prevent_invitation_identity_changes()")
    op.execute("DROP POLICY IF EXISTS invitations_update_tenant ON invitations")
    op.execute("DROP POLICY IF EXISTS invitations_insert_tenant ON invitations")
    op.execute("DROP POLICY IF EXISTS invitations_select_tenant ON invitations")
    op.execute("ALTER TABLE invitations NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitations DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_invitations_expires_at", table_name="invitations")
    op.drop_index("ix_invitations_invited_email", table_name="invitations")
    op.drop_index("ix_invitations_invited_by_user_id", table_name="invitations")
    op.drop_index("ix_invitations_company_id", table_name="invitations")
    op.drop_table("invitations")
