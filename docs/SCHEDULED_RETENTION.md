# Scheduled conversation retention

The scheduled worker is separate from the API runtime and uses a dedicated PostgreSQL login.

## Database role

A DBA must provision the login before applying migration `0014_scheduled_retention_worker`:

```sql
CREATE ROLE vandal_retention_worker
  LOGIN PASSWORD '<generate-a-unique-secret>'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT CONNECT ON DATABASE vandal TO vandal_retention_worker;
GRANT USAGE ON SCHEMA public TO vandal_retention_worker;
```

The migration grants this role EXECUTE on exactly one SECURITY DEFINER function. It does not grant SELECT, INSERT, UPDATE, DELETE, BYPASSRLS, or ownership on tenant tables. The function is owned by `vandal_migrator`, pins `search_path=pg_catalog`, checks `session_user`, and uses transaction-local context to call the existing tenant-authorized purge routine. It records counts only in `retention_worker_audit`; no conversation or memory content is logged.

Do not reuse the application, operator, bootstrap, or migration credentials for this worker. Store the generated password only in the staging secret manager.

## GitHub Actions staging schedule

The workflow `.github/workflows/scheduled-retention.yml` runs daily at 02:17 UTC and can also be started manually. Configure the GitHub Actions Environment named `staging` with this secret:

- `RETENTION_DATABASE_URL`: `postgresql+psycopg://vandal_retention_worker:<secret>@<staging-host>:5432/<database>?sslmode=verify-full`

The staging CA bundle must be available to libpq/psycopg through the provider's supported CA configuration. Never put the URL or password in repository variables, workflow YAML, logs, or chat.

The worker processes every tenant with an active Owner/Admin in batches of at most 500, commits each global pass, and repeats up to 20 times. A PostgreSQL advisory lock prevents overlapping runs. If more expired rows remain after the configured cap, the workflow fails visibly and the next scheduled run can continue. Tenants with no active Owner/Admin are counted as skipped and require an operator review.

## Validation and rollout

1. Apply migrations through `0014_scheduled_retention_worker` in staging.
2. Provision the dedicated role and verify it has no table privileges and no BYPASSRLS.
3. Add the staging Environment secret; never use production credentials in this workflow.
4. Manually dispatch the workflow once and inspect the aggregate counts and audit rows.
5. Confirm the next scheduled run succeeds before treating automatic retention as operational.

Until the staging workflow has run successfully with real staging credentials, the schedule is configured in code but automatic deletion is **not yet verified or enabled in the deployed environment**.
