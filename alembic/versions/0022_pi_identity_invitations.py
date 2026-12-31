"""Add Pi-UID-bound company invitations for Pi-only accounts.

Revision ID: 0022_pi_identity_invitations
Revises: 0021_pi_user_provisioning
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0022_pi_identity_invitations"
down_revision: Union[str, None] = "0021_pi_user_provisioning"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PI_SESSION_ISSUER = "https://vandal-business.com/identity/pi"


def upgrade() -> None:
    op.create_table(
        "pi_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("accepted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("pi_uid", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("token_hash", name="uq_pi_invitations_token_hash"),
        sa.CheckConstraint("role IN ('admin', 'employee')", name="ck_pi_invitations_role"),
        sa.CheckConstraint("length(pi_uid) BETWEEN 1 AND 255", name="ck_pi_invitations_uid_length"),
        sa.CheckConstraint("length(token_hash) = 64", name="ck_pi_invitations_token_hash_length"),
        sa.CheckConstraint("(accepted_at IS NULL) = (accepted_by_user_id IS NULL)", name="ck_pi_invitations_acceptance_actor_consistency"),
        sa.CheckConstraint("accepted_at IS NULL OR revoked_at IS NULL", name="ck_pi_invitations_not_accepted_and_revoked"),
    )
    op.create_index("ix_pi_invitations_company_id", "pi_invitations", ["company_id"])
    op.create_index("ix_pi_invitations_company_uid", "pi_invitations", ["company_id", "pi_uid"])
    op.create_index("ix_pi_invitations_expires_at", "pi_invitations", ["expires_at"])

    op.execute("ALTER TABLE pi_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pi_invitations FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY pi_invitations_select_tenant ON pi_invitations
        FOR SELECT
        USING (
            (
                company_id = nullif(current_setting('app.company_id', true), '')::uuid
                AND EXISTS (
                    SELECT 1 FROM memberships AS m
                    WHERE m.company_id = pi_invitations.company_id
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE
                      AND m.role IN ('owner', 'admin')
                )
            )
            OR (
                nullif(current_setting('app.oidc_issuer', true), '') = '{PI_SESSION_ISSUER}'
                AND pi_uid = nullif(current_setting('app.oidc_subject', true), '')
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY pi_invitations_insert_tenant ON pi_invitations
        FOR INSERT
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND invited_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
            AND EXISTS (
                SELECT 1 FROM memberships AS m
                WHERE m.company_id = pi_invitations.company_id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
                  AND m.role IN ('owner', 'admin')
            )
            AND (
                pi_invitations.role = 'employee'
                OR EXISTS (
                    SELECT 1 FROM memberships AS owner_membership
                    WHERE owner_membership.company_id = pi_invitations.company_id
                      AND owner_membership.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND owner_membership.is_active IS TRUE
                      AND owner_membership.role = 'owner'
                )
            )
        )
        """
    )
    op.execute(
        f"""
        CREATE POLICY pi_invitations_update_tenant ON pi_invitations
        FOR UPDATE
        USING (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
            AND accepted_at IS NULL
            AND revoked_at IS NULL
            AND (
                (
                    nullif(current_setting('app.oidc_issuer', true), '') = '{PI_SESSION_ISSUER}'
                    AND pi_uid = nullif(current_setting('app.oidc_subject', true), '')
                    AND expires_at > now()
                )
                OR EXISTS (
                    SELECT 1 FROM memberships AS m
                    WHERE m.company_id = pi_invitations.company_id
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
                    accepted_at IS NOT NULL
                    AND accepted_by_user_id = nullif(current_setting('app.user_id', true), '')::uuid
                    AND revoked_at IS NULL
                    AND nullif(current_setting('app.oidc_issuer', true), '') = '{PI_SESSION_ISSUER}'
                    AND pi_uid = nullif(current_setting('app.oidc_subject', true), '')
                    AND expires_at > now()
                )
                OR (
                    revoked_at IS NOT NULL
                    AND accepted_at IS NULL
                    AND accepted_by_user_id IS NULL
                    AND EXISTS (
                        SELECT 1 FROM memberships AS m
                        WHERE m.company_id = pi_invitations.company_id
                          AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                          AND m.is_active IS TRUE
                          AND m.role IN ('owner', 'admin')
                    )
                    AND (
                        pi_invitations.role = 'employee'
                        OR EXISTS (
                            SELECT 1 FROM memberships AS owner_membership
                            WHERE owner_membership.company_id = pi_invitations.company_id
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
    op.execute(
        """
        CREATE FUNCTION prevent_pi_invitation_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        AS '
        BEGIN
            IF ROW(
                NEW.id, NEW.company_id, NEW.invited_by_user_id, NEW.pi_uid,
                NEW.role, NEW.token_hash, NEW.expires_at, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.company_id, OLD.invited_by_user_id, OLD.pi_uid,
                OLD.role, OLD.token_hash, OLD.expires_at, OLD.created_at
            ) THEN
                RAISE EXCEPTION ''Pi invitation identity fields are immutable''
                    USING ERRCODE = ''check_violation'';
            END IF;
            IF OLD.accepted_at IS NOT NULL OR OLD.revoked_at IS NOT NULL THEN
                IF ROW(NEW.accepted_at, NEW.accepted_by_user_id, NEW.revoked_at)
                    IS DISTINCT FROM ROW(OLD.accepted_at, OLD.accepted_by_user_id, OLD.revoked_at) THEN
                    RAISE EXCEPTION ''Pi invitation terminal state is immutable''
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
        CREATE TRIGGER pi_invitations_immutable_fields
        BEFORE UPDATE ON pi_invitations
        FOR EACH ROW
        EXECUTE FUNCTION prevent_pi_invitation_identity_changes()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS pi_invitations_immutable_fields ON pi_invitations")
    op.execute("DROP FUNCTION IF EXISTS prevent_pi_invitation_identity_changes()")
    op.execute("DROP POLICY IF EXISTS pi_invitations_update_tenant ON pi_invitations")
    op.execute("DROP POLICY IF EXISTS pi_invitations_insert_tenant ON pi_invitations")
    op.execute("DROP POLICY IF EXISTS pi_invitations_select_tenant ON pi_invitations")
    op.execute("ALTER TABLE pi_invitations NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pi_invitations DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_pi_invitations_expires_at", table_name="pi_invitations")
    op.drop_index("ix_pi_invitations_company_uid", table_name="pi_invitations")
    op.drop_index("ix_pi_invitations_company_id", table_name="pi_invitations")
    op.drop_table("pi_invitations")
