"""Add user-bound, single-use Pi identity linking.

Revision ID: 0018_pi_identity_links
Revises: 0017_retention_guard
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0018_pi_identity_links"
down_revision: Union[str, None] = "0017_retention_guard"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pi_identity_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("pi_uid", sa.String(255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("token_hash", name="uq_pi_identity_links_token_hash"),
        sa.CheckConstraint("length(token_hash) = 64", name="ck_pi_identity_links_token_hash"),
        sa.CheckConstraint("pi_uid IS NULL OR length(pi_uid) BETWEEN 1 AND 255", name="ck_pi_identity_links_pi_uid"),
        sa.CheckConstraint(
            "(pi_uid IS NULL AND linked_at IS NULL) OR "
            "(pi_uid IS NOT NULL AND linked_at IS NOT NULL AND consumed_at IS NOT NULL)",
            name="ck_pi_identity_links_link_state",
        ),
    )
    op.create_index("ix_pi_identity_links_user_id", "pi_identity_links", ["user_id"])
    op.create_index(
        "uq_pi_identity_links_one_pending_per_user",
        "pi_identity_links", ["user_id"], unique=True,
        postgresql_where=sa.text("pi_uid IS NULL"),
    )
    op.create_index(
        "uq_pi_identity_links_one_link_per_user",
        "pi_identity_links", ["user_id"], unique=True,
        postgresql_where=sa.text("pi_uid IS NOT NULL"),
    )
    op.create_index(
        "uq_pi_identity_links_pi_uid",
        "pi_identity_links", ["pi_uid"], unique=True,
        postgresql_where=sa.text("pi_uid IS NOT NULL"),
    )
    op.execute("ALTER TABLE public.pi_identity_links ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.pi_identity_links FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE public.pi_identity_links FROM PUBLIC")
    op.execute("""
        CREATE POLICY pi_identity_links_self ON public.pi_identity_links
        FOR ALL
        USING (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
        WITH CHECK (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
    """)

    op.execute("""
        DO $grant$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vandal_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.pi_identity_links TO vandal_app;
            END IF;
        END
        $grant$
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS pi_identity_links_self ON public.pi_identity_links")
    op.drop_table("pi_identity_links")
