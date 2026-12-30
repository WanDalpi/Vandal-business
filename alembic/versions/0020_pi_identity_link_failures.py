"""Allow privacy-safe failed Pi identity-link audit outcomes.

Revision ID: 0020_pi_identity_link_failures
Revises: 0019_pi_identity_link_audit
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0020_pi_identity_link_failures"
down_revision: Union[str, None] = "0019_pi_identity_link_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_pi_identity_link_audit_event_type",
        "pi_identity_link_audit_events",
        type_="check",
    )
    op.drop_constraint(
        "ck_pi_identity_link_audit_outcome",
        "pi_identity_link_audit_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_pi_identity_link_audit_event_type",
        "pi_identity_link_audit_events",
        "event_type IN ('pi.identity.linked', 'pi.identity.link_failed')",
    )
    op.create_check_constraint(
        "ck_pi_identity_link_audit_outcome",
        "pi_identity_link_audit_events",
        "outcome IN ('success', 'failure')",
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM pi_identity_link_audit_events "
        "WHERE event_type <> 'pi.identity.linked' OR outcome <> 'success'"
    )
    op.drop_constraint(
        "ck_pi_identity_link_audit_event_type",
        "pi_identity_link_audit_events",
        type_="check",
    )
    op.drop_constraint(
        "ck_pi_identity_link_audit_outcome",
        "pi_identity_link_audit_events",
        type_="check",
    )
    op.create_check_constraint(
        "ck_pi_identity_link_audit_event_type",
        "pi_identity_link_audit_events",
        "event_type = 'pi.identity.linked'",
    )
    op.create_check_constraint(
        "ck_pi_identity_link_audit_outcome",
        "pi_identity_link_audit_events",
        "outcome = 'success'",
    )
