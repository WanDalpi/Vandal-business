# Isolated staging provisioning runbook — Frankfurt

Status: blueprint prepared; no resources provisioned and no deployment performed.

## Target architecture

- Application: dedicated Render web service in Frankfurt.
- Database: a new, dedicated Neon PostgreSQL project in AWS Frankfurt (`aws-eu-central-1`).
- Cache and rate limiting: a new, dedicated Upstash Redis database in Frankfurt, using TLS.
- Identity: the existing Auth0 Development tenant and a dedicated non-production API/client.
- CI secrets: separate GitHub Environments named `staging` and `auth0-nonprod`.

The Render Blueprint in `render.yaml` defines only the application service. It does not create Neon or Upstash resources and does not contain credentials.

## Safety gates

1. Use synthetic users, companies, and customer messages only. Never copy production data or backups into staging.
2. Do not reuse production Auth0 clients, client secrets, database credentials, Redis credentials, or API keys.
3. Render automatic deployment is disabled. A service deployment must be a deliberate owner action after reviewing the commit and protected environment variables.
4. Do not put credentials in Git, pull requests, issues, chat, logs, or CI output.
5. The web service receives only the database runtime-role URL. Migration, backup, bootstrap, operator, and retention-worker credentials must remain separate.
6. No paid resource is to be created until the owner has reviewed the provider's current price and explicitly approved the spend.
7. No production environment, domain, database, or secret is modified by this blueprint.

## 1. Neon PostgreSQL

Create a new staging project in AWS Frankfurt (`aws-eu-central-1`). Do not branch from or restore a production database.

Use separate least-privilege roles:
- runtime role for the API, with RLS enforced and no superuser or `BYPASSRLS`;
- migration role for reviewed Alembic migrations only;
- dedicated retention-worker role after the retention migration is reviewed;
- separate backup/restore operator role for the isolated recovery drill.

Use the provider's TLS-enabled connection string and require `sslmode=verify-full`. The application URL must use `postgresql+psycopg://`.

Before the first app start, verify the project identity and role, apply reviewed migrations from a trusted operator environment, and verify the resulting Alembic revision. Never run schema migrations automatically at web-service startup.

## 2. Upstash Redis

Create a new Redis database dedicated to staging. Do not share a production or unrelated application database.

- Use the TLS endpoint (`rediss://`) with certificate and hostname verification.
- Use a dedicated credential and the minimum command permissions required by the app.
- Review the provider's documented persistence, backup, retention, and recovery guarantees for the selected plan.
- Do not assume that managed Redis exposes native `CONFIG`, AOF, RDB, or `maxmemory-policy` inspection commands. Verify provider-managed persistence in the provider console and preserve the evidence.
- Do not widen ACLs merely to make a diagnostic workflow pass.

The application uses Redis for shared token revocation and rate limiting and intentionally fails closed when the revocation store is unavailable.

## 3. Render application service

The Blueprint defines `vandal-business-staging` in Frankfurt on Render's Free plan with automatic deploy disabled. This avoids committing to a paid Render instance. Free services are for testing only: they spin down after 15 minutes without inbound traffic, take about a minute to wake, have ephemeral local storage, and may be suspended if they initiate unusually high outbound traffic. They are not suitable for production. See [Render's free-instance limits](https://render.com/docs/free). This repository change does not create or deploy the service.

Enter the following values only through Render's protected environment-variable interface:
- `APP_ENV=staging`;
- `DATABASE_URL`: dedicated Neon staging runtime-role URL with `sslmode=verify-full`;
- `REDIS_URL`: dedicated Upstash TLS URL;
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `OIDC_ALLOWED_CLIENT_IDS`: values from the non-production Auth0 tenant;
- `OPENAI_API_KEY`: a dedicated staging-only secret, required for draft generation and knowledge embeddings. Never reuse a production key;
- `CONVERSATION_RETENTION_DAYS=30` (declared explicitly by the Blueprint).

The `/` health check is liveness only. It does not prove database connectivity, Redis readiness, authentication, or tenant isolation.

## 4. Auth0 non-production

Use the existing Auth0 Development tenant, not a production tenant or production client. The dedicated live RFC 9068 validation is prepared in PR #78 and uses the separate GitHub Environment `auth0-nonprod`.

Required values and secrets are documented in `docs/security/AUTH0_NONPROD_RFC9068_TEST.md` in PR #78. Run the manual workflow only after the PR is integrated and the dedicated environment is configured. A skipped test is not a pass.

## 5. Staging acceptance sequence

After the infrastructure and credentials are deliberately provisioned, the acceptance gates are:

1. Verify PostgreSQL TLS 1.2+ and the connected database/project identity.
2. Verify Redis TLS, PING, provider persistence configuration, and fail-closed behavior.
3. Apply migrations with the migration-only role; verify RLS and tenant boundaries with synthetic tenants.
4. Run the live Auth0 RFC 9068 validation with the dedicated non-production M2M client.
5. Provision and run the least-privilege retention worker against synthetic expired data; verify counts-only audit evidence.
6. Perform a backup and restore drill against a disposable isolated staging database. Never restore over the active staging database.
7. Run the full user journey: login, choose company, receive customer message, generate AI decision, employee approval, audit record, retention.

A successful CI workflow or HTTP liveness response is not evidence that these live provider checks have passed. Record the workflow URL, timestamp, tested resource identity (never credentials), and result for each gate.

## Cost and lifecycle

Check current provider pricing, regional availability, quotas, backup retention, and deletion rules before creating resources. Start with the smallest suitable isolated resources, configure spend alerts where available, and remove disposable restore resources after evidence is captured.

## Readiness definition

Staging is not ready until the real Auth0, PostgreSQL, Redis, retention, backup/restore, and end-to-end user journey checks have been executed and evidenced. This blueprint alone does not make the application production-ready.
