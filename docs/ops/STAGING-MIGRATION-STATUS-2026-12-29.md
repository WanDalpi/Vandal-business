# VANDAL BUSINESS — staging migration status

**Date:** 2026-12-29  
**Environment:** staging only  
**Repository:** `WanDalpi/Vandal-business`  
**Database branch:** `vandal-staging`  
**Database:** `neondb`

## Verified result

- GitHub Actions staging migration workflow run: [52573567046](https://github.com/WanDalpi/Vandal-business/actions/runs/52573567046)
- Job `migrate` (ID `162707254676`): **completed successfully**.
- Dependency installation and migration-connection validation: passed.
- Forward-only Alembic migrations: passed.
- Reported database revision: `0017_retention_guard (head)`.
- Read-only Neon catalog inspection confirmed **20 tables in the `public` schema**, including `alembic_version`, tenant/company identity, audit, knowledge/document, conversation/memory, decision-run, integration, invitation, membership, and retention tables.

## Scope and safety

This result applies to the non-production `vandal-staging` branch only. No production database migration or production deployment is recorded by this status note. No credentials, connection strings, or secret values belong in this document.

## Next verification gates

1. Inspect table grants and role ownership for the runtime and migration roles.
2. Verify row-level security is enabled and policies enforce tenant isolation.
3. Verify Render staging connects to this exact Neon staging branch.
4. Run application-level health, authentication, and tenant-isolation tests.

**Status:** staging database schema is migrated to Alembic head; application and security acceptance checks remain outstanding.
