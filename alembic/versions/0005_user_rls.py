"""Enable restricted RLS for the global identity directory.

Revision ID: 0005_user_rls
Revises: 0004_invitations
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005_user_rls"
down_revision: Union[str, None] = "0004_invitations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE users FORCE ROW LEVEL SECURITY")

    op.execute(
        """
        CREATE POLICY users_select_identity ON users
        FOR SELECT
        USING (
            (
                issuer = nullif(current_setting('app.oidc_issuer', true), '')
                AND subject = nullif(current_setting('app.oidc_subject', true), '')
            )
            OR id = nullif(current_setting('app.user_id', true), '')::uuid
            OR (
                id = nullif(current_setting('app.target_user_id', true), '')::uuid
                AND EXISTS (
                    SELECT 1 FROM memberships AS m
                    WHERE m.company_id = nullif(current_setting('app.company_id', true), '')::uuid
                      AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.is_active IS TRUE
                      AND m.role IN ('owner', 'admin')
                )
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY users_insert_verified_invitation ON users
        FOR INSERT
        WITH CHECK (
            issuer = nullif(current_setting('app.oidc_issuer', true), '')
            AND subject = nullif(current_setting('app.oidc_subject', true), '')
            AND email = lower(nullif(current_setting('app.invited_email', true), ''))
            AND status = 'active'
        )
        """
    )
    op.execute(
        """
        CREATE POLICY users_update_verified_self ON users
        FOR UPDATE
        USING (
            id = nullif(current_setting('app.user_id', true), '')::uuid
        )
        WITH CHECK (
            id = nullif(current_setting('app.user_id', true), '')::uuid
            AND issuer = nullif(current_setting('app.oidc_issuer', true), '')
            AND subject = nullif(current_setting('app.oidc_subject', true), '')
            AND email = lower(nullif(current_setting('app.invited_email', true), ''))
        )
        """
    )

    op.execute(
        """
        CREATE FUNCTION prevent_user_identity_changes()
        RETURNS trigger
        LANGUAGE plpgsql
        AS '
        BEGIN
            IF ROW(
                NEW.id, NEW.issuer, NEW.subject, NEW.status, NEW.display_name, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.issuer, OLD.subject, OLD.status, OLD.display_name, OLD.created_at
            ) THEN
                RAISE EXCEPTION ''User identity and account status are immutable to the runtime role''
                    USING ERRCODE = ''check_violation'';
            END IF;
            RETURN NEW;
        END;
        '
        """
    )
    op.execute(
        """
        CREATE TRIGGER users_immutable_identity
        BEFORE UPDATE ON users
        FOR EACH ROW
        EXECUTE FUNCTION prevent_user_identity_changes()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS users_immutable_identity ON users")
    op.execute("DROP FUNCTION IF EXISTS prevent_user_identity_changes()")
    op.execute("DROP POLICY IF EXISTS users_update_verified_self ON users")
    op.execute("DROP POLICY IF EXISTS users_insert_verified_invitation ON users")
    op.execute("DROP POLICY IF EXISTS users_select_identity ON users")
    op.execute("ALTER TABLE users NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY")
