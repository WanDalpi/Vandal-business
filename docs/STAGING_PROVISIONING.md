# Staging provisioning runbook — Frankfurt

## Target architecture

- **Application:** Render Web Service, Frankfurt region, Starter instance.
- **Database:** Neon PostgreSQL, AWS Frankfurt region `aws-eu-central-1`, dedicated staging project.
- **Cache / rate limiting:** Upstash Redis, Frankfurt region, dedicated staging database with TLS.
- **Identity:** Auth0 non-production tenant/application, separate from any production tenant.
- **Secrets and validation:** GitHub Actions Environments `staging` and `auth0-nonprod`.

The repository contains a Render Blueprint in `render.yaml`. It provisions only the application service. Neon and Upstash are intentionally external and must be created as separate staging resources; this prevents an accidental shared database/cache and makes provider-specific retention, backups, TLS, and access controls explicit.

## Safety boundaries

1. Use synthetic test accounts and synthetic business/customer data only. Do not copy production data or production backups into staging.
2. Do not reuse production Auth0 clients, signing secrets, database credentials, Redis credentials, API keys, or GitHub environment secrets.
3. Keep the Render service's automatic deploy disabled. A deployment is a deliberate operator action after reviewing the selected commit and environment variables.
4. Never commit connection strings or paste credentials into pull requests, issues, chat, logs, or CI output.
5. Do not use database owner, migration, bootstrap, operator, or retention-worker credentials as the API runtime role.
6. Do not widen managed-service ACLs just to make a diagnostic workflow green.
7. Provisioning paid resources requires explicit owner approval. This runbook and Blueprint do not create resources by themselves.

## 1. Neon PostgreSQL

Create a **new project** for staging in AWS Frankfurt (`aws-eu-central-1`). Do not select or branch from a production database.

Create separate roles with the repository's least-privilege model:

- migration role: used only for reviewed Alembic migrations;
- runtime role: application permissions only, with RLS enforced and no table-owner or `BYPASSRLS` privileges;
- retention worker role: only after the scheduled-retention migration and role setup are reviewed; use its dedicated execute-only function privilege;
- backup/restore test role: only for the isolated backup drill.

Use the provider's TLS-enabled connection string and require `sslmode=verify-full`. SQLAlchemy URL scheme must be `postgresql+psycopg://`. The app runtime secret is `DATABASE_URL`; the migration and backup credentials must not be stored in the Render app service.

After provisioning, verify the connected session reports TLS in `pg_stat_ssl`. Run the repository's manual `staging-infrastructure-validation` workflow.

## 2. Upstash Redis

Create a **new, paid (non-Free) Redis database** in Frankfurt dedicated to staging. Never reuse another app's or production's database. The paid tier is selected to avoid the Free-tier inactivity lifecycle and to obtain the provider's paid-tier redundancy. Confirm current plan features and costs in the Upstash console before provisioning.

**The provider-specific durability contract is not Redis OSS AOF/RDB.** Upstash documents durable storage as always enabled: writes are stored in memory and block storage, with paid-tier redundancy. Its eviction control is separate from Redis OSS `maxmemory-policy`: keep Upstash **Eviction disabled**. When the database reaches its storage limit, writes should be rejected rather than old keys being deleted. Do not attempt to configure `appendonly`, `save`, `CONFIG GET`, or require `INFO persistence` as proof of Upstash durability.

- Use the Upstash TCP endpoint with a `rediss://default:<TOKEN>@<HOST>:<PORT>/0` URL. TLS is enabled by Upstash and cannot be disabled; the application must still verify the certificate chain and hostname.
- Keep **Eviction disabled** in the Upstash console. This preserves keys in durable storage; ordinary key TTL expiry (the rate-limit window is 60 seconds) remains intentional.
- Enable **daily backups** on the paid plan. Record the actual backup retention shown in the console; do not assume a retention period from the plan name.
- Use a dedicated database token and least-privilege ACLs for the application's required commands (including `EVAL`/Lua, `INCR`, `PTTL`, and `PEXPIRE`). Do not grant `CONFIG` or broad administrative commands to the app.
- Before setting the GitHub Environment variable `STAGING_REDIS_DURABILITY_ATTESTED=true`, an operator must verify and record: database identity/Frankfurt region, paid non-Free plan, Durable Storage active (provider-managed), Eviction disabled, daily backups enabled, and the displayed backup retention. The variable is an operator attestation, not a programmatic proof of provider internals.

Upstash references: [Durable Storage](https://upstash.com/docs/redis/features/durability), [Eviction](https://upstash.com/docs/redis/features/eviction), [TLS and client connection](https://upstash.com/docs/redis/howto/connect-client), [Production checklist and backups](https://upstash.com/docs/redis/help/production-checklist).

Set the Render `REDIS_URL` secret and GitHub Environment secret `STAGING_REDIS_URL` independently. Redis is used only for shared rate-limit counters in the current application; PostgreSQL remains the source of truth for business and tenant data. The counters expire after 60 seconds. The API intentionally fails closed with HTTP 503 when Redis is unavailable.

## 3. Render Web Service

Create a Render Blueprint deployment from this repository and select `render.yaml`. Confirm:

- service name: `vandal-business-staging`;
- region: Frankfurt;
- instance: Starter (non-sleeping staging target);
- automatic deploy: disabled;
- health check: `/` (liveness only; it does not prove database or Redis readiness).

Enter the prompted values directly in Render's protected environment-variable UI:

- `DATABASE_URL`: dedicated Neon staging runtime-role URL with `sslmode=verify-full`;
- `REDIS_URL`: dedicated Upstash TLS URL (`rediss://`);
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `OIDC_ALLOWED_CLIENT_IDS`: values from the non-production Auth0 API/client configuration;
- `OPENAI_API_KEY`: a staging-only API key with a bounded project budget (optional until draft-generation testing).

Do not put migration, bootstrap, backup, or retention-worker credentials in the web service. Apply database migrations through a separate reviewed operator workflow, not the web process startup command. Before the first app deployment, run the reviewed Alembic upgrade from a trusted operator environment using the dedicated migration role; verify the target host/project is the staging database and capture the resulting Alembic revision. Never enable automatic schema migrations during Render startup.

## 4. Auth0 non-production

Use a separate Auth0 non-production tenant or isolated application. Configure an API audience and an approved machine/user client that issues RFC 9068 JWT access tokens with `typ=at+jwt` (or `application/at+jwt`), RS256 signing, and the required `client_id`, `jti`, `iat`, `exp`, `iss`, `aud`, and `sub` claims.

Configure GitHub Environment `auth0-nonprod` according to PR #55. Do not reuse a production client secret. Run the manual Auth0 validation workflow only after the values are entered in GitHub.

## 5. GitHub Environments and live checks

Create GitHub Environment `staging` and set:

- secret `STAGING_DATABASE_URL`: staging runtime-role URL, not a privileged URL;
- secret `STAGING_REDIS_URL`: staging Redis TLS URL;
- secret `RETENTION_DATABASE_URL`: only after PR #57's role/function migration has been reviewed and the dedicated role is provisioned; never substitute the app or migration role.

Keep the Auth0 values in the separate `auth0-nonprod` environment.

Run the following manually after service provisioning and before declaring staging ready:

1. PR #55 Auth0 non-production validation.
2. PR #58 PostgreSQL TLS and Redis durability validation.
3. Scheduled retention worker dry operational check / controlled synthetic-data execution after the dedicated role is provisioned.
4. Backup + restore drill against a **disposable isolated staging database** containing synthetic data only. Do not restore over the active staging database or copy its contents to a GitHub-hosted runner.
5. End-to-end tests for login, tenant isolation, role boundaries, Redis outage/fail-closed behavior, migrations, retention, and backup recovery.

A green GitHub CI run is not evidence that a live provider endpoint has passed. Record the workflow run URL, timestamp, tested resource identity (not credentials), and outcome in the staging evidence log.

## 6. Cost and lifecycle controls

The Render Starter instance is selected to avoid sleep during integration tests; it is a paid resource. Neon and Upstash costs depend on current plans, usage, storage, and retention. Check current provider pricing and Frankfurt availability in each provider console before creation.

Apply usage alerts/budgets where offered. Keep staging small, do not enable autoscaling, and delete disposable restore databases after evidence is captured. Pause or remove the staging service when not needed, while retaining only the minimum backups required for the agreed test window.

## Readiness gate

Staging is **not ready** until live Auth0, PostgreSQL TLS, Redis TLS/persistence, least-privilege database roles, scheduled retention, and an isolated restore have all been executed and evidenced. Blueprint creation or a healthy HTTP liveness check alone is not readiness.
