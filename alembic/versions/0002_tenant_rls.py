"""Enable tenant isolation with PostgreSQL row-level security.

Revision ID: 0002_tenant_rls
Revises: 0001_identity_company
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002_tenant_rls"
down_revision: Union[str, None] = "0001_identity_company"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The application role must be a non-owner, non-superuser role without BYPASSRLS.
    op.execute("ALTER TABLE companies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE companies FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships FORCE ROW LEVEL SECURITY")

    # During membership resolution app.company_id is not set yet. The user may
    # see only their own active memberships and the matching company profile.
    op.execute(
        """
        CREATE POLICY companies_select_tenant ON companies
        FOR SELECT
        USING (
            id = nullif(current_setting('app.company_id', true), '')::uuid
            OR EXISTS (
                SELECT 1
                FROM memberships AS m
                WHERE m.company_id = companies.id
                  AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                  AND m.is_active IS TRUE
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY companies_insert_tenant ON companies
        FOR INSERT
        WITH CHECK (
            id = nullif(current_setting('app.company_id', true), '')::uuid
        )
        """
    )
    op.execute(
        """
        CREATE POLICY companies_update_tenant ON companies
        FOR UPDATE
        USING (id = nullif(current_setting('app.company_id', true), '')::uuid)
        WITH CHECK (id = nullif(current_setting('app.company_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY companies_delete_tenant ON companies
        FOR DELETE
        USING (id = nullif(current_setting('app.company_id', true), '')::uuid)
        """
    )

    # Own memberships are visible while resolving a tenant. Once a company is
    # selected, its roster is visible to application code; role checks remain
    # enforced by the API authorization layer.
    op.execute(
        """
        CREATE POLICY memberships_select_tenant ON memberships
        FOR SELECT
        USING (
            user_id = nullif(current_setting('app.user_id', true), '')::uuid
            OR company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
        """
    )
    op.execute(
        """
        CREATE POLICY memberships_insert_tenant ON memberships
        FOR INSERT
        WITH CHECK (
            company_id = nullif(current_setting('app.company_id', true), '')::uuid
        )
        """
    )
    op.execute(
        """
        CREATE POLICY memberships_update_tenant ON memberships
        FOR UPDATE
        USING (company_id = nullif(current_setting('app.company_id', true), '')::uuid)
        WITH CHECK (company_id = nullif(current_setting('app.company_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY memberships_delete_tenant ON memberships
        FOR DELETE
        USING (company_id = nullif(current_setting('app.company_id', true), '')::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS memberships_delete_tenant ON memberships")
    op.execute("DROP POLICY IF EXISTS memberships_update_tenant ON memberships")
    op.execute("DROP POLICY IF EXISTS memberships_insert_tenant ON memberships")
    op.execute("DROP POLICY IF EXISTS memberships_select_tenant ON memberships")
    op.execute("DROP POLICY IF EXISTS companies_delete_tenant ON companies")
    op.execute("DROP POLICY IF EXISTS companies_update_tenant ON companies")
    op.execute("DROP POLICY IF EXISTS companies_insert_tenant ON companies")
    op.execute("DROP POLICY IF EXISTS companies_select_tenant ON companies")
    op.execute("ALTER TABLE memberships NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE companies NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE companies DISABLE ROW LEVEL SECURITY")
