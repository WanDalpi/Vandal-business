"""Allow verified Pi identities to provision isolated VANDAL user rows.

Revision ID: 0021_pi_user_provisioning
Revises: 0020_pi_identity_link_failures
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0021_pi_user_provisioning"
down_revision: Union[str, None] = "0020_pi_identity_link_failures"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PI_SESSION_ISSUER = "https://vandal-business.com/identity/pi"


def upgrade() -> None:
    # The application sets these transaction-local values only after the Pi
    # access token has been verified against the fixed Pi /v2/me endpoint.
    op.execute(
        f"""
        CREATE POLICY users_insert_verified_pi_identity ON users
        FOR INSERT
        WITH CHECK (
            issuer = '{PI_SESSION_ISSUER}'
            AND issuer = nullif(current_setting('app.oidc_issuer', true), '')
            AND subject = nullif(current_setting('app.oidc_subject', true), '')
            AND email IS NULL
            AND status = 'active'
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS users_insert_verified_pi_identity ON users")
