"""Add append-only audit events for Pi identity linking.

Revision ID: 0019_pi_identity_link_audit
Revises: 0018_pi_identity_links
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0019_pi_identity_link_audit"
down_revision: Union[str, None] = "0018_pi_identity_links"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pi_identity_link_audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "event_type = 'pi.identity.linked'",
            name="ck_pi_identity_link_audit_event_type",
        ),
        sa.CheckConstraint("outcome = 'success'", name="ck_pi_identity_link_audit_outcome"),
    )
    op.create_index(
        "ix_pi_identity_link_audit_events_user_id",
        "pi_identity_link_audit_events",
        ["user_id"],
    )
    op.create_index(
        "ix_pi_identity_link_audit_events_occurred_at",
        "pi_identity_link_audit_events",
        ["occurred_at"],
    )
    op.execute("ALTER TABLE public.pi_identity_link_audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.pi_identity_link_audit_events FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE public.pi_identity_link_audit_events FROM PUBLIC")
    op.execute("""
        CREATE POLICY pi_identity_link_audit_events_self
        ON public.pi_identity_link_audit_events
        FOR ALL
        USING (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
        WITH CHECK (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
    """)
    op.execute("""
        DO $grant$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT ON TABLE public.pi_identity_link_audit_events TO vandal_app;
            END IF;
        END
        $grant$
    """)


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS pi_identity_link_audit_events_self "
        "ON public.pi_identity_link_audit_events"
    )
    op.drop_table("pi_identity_link_audit_events")
