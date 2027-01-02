"""Restrict first-company creation to verified Pi identities without membership.

Revision ID: 0023_pi_first_workspace
Revises: 0022_pi_identity_invitations
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0023_pi_first_workspace"
down_revision: Union[str, None] = "0022_pi_identity_invitations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PI_SESSION_ISSUER = "https://vandal-business.com/identity/pi"


def upgrade() -> None:
    # The runtime role receives only INSERT; the RLS policy below remains the
    # authority that limits this privilege to a verified Pi first-workspace flow.
    op.execute("GRANT INSERT ON companies TO vandal_app")

    # A company INSERT is allowed only for a verified Pi-session identity that
    # currently has no active membership. The API also locks the user row and
    # creates the company, owner membership and audit event in one transaction.
    op.execute("DROP POLICY IF EXISTS companies_insert_tenant ON companies")
    op.execute(
        f"""
        CREATE POLICY companies_insert_tenant ON companies
        FOR INSERT
        WITH CHECK (
            id = nullif(current_setting('app.company_id', true), '')::uuid
            AND nullif(current_setting('app.oidc_issuer', true), '') = '{PI_SESSION_ISSUER}'
            AND EXISTS (
                SELECT 1
                FROM users AS u
                WHERE u.id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND u.issuer = 'https://vandal-business.com/identity/pi'
                  AND u.subject = nullif(current_setting('app.oidc_subject', true), '')
                  AND u.status = 'active'
            )
            AND NOT EXISTS (
                SELECT 1
                FROM memberships AS m
                WHERE m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
            )
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS companies_insert_tenant ON companies")
    op.execute("REVOKE INSERT ON companies FROM vandal_app")
    op.execute(
        """
        CREATE POLICY companies_insert_tenant ON companies
        FOR INSERT
        WITH CHECK (
            id = nullif(current_setting('app.company_id', true), '')::uuid
        )
        """
    )
