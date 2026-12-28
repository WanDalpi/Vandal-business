# Isolated staging provisioning runbook — Frankfurt

Status as of 2026-12-28: the operator workspace UI is merged to `main` (PR #107) and the assistant input limit fix is merged (PR #108). The latest observed Render staging deploy is commit `fba97d125bed5d084edbbbe564027c4cb7b083e8`, matching current `main` and including the workspace UI. The public `/app` shell and `/` liveness endpoint responded after a transient instance restart; this does not establish staging acceptance, authenticated-flow readiness, provider connectivity, database/cache security, or tenant isolation.

## Target architecture

- Application: dedicated Render web service in Frankfurt.
- Database: a new, dedicated Neon PostgreSQL project in AWS Frankfurt (`aws-eu-central-1`).
- Cache and rate limiting: a new, dedicated Upstash Redis database in Frankfurt, using TLS.
- Identity: a newly created Auth0 Development tenant and a dedicated non-production API/client.
- AI: a dedicated OpenAI API project/key for staging, with usage limits and budget alerts where available.
- CI secrets: separate GitHub Environments named `staging` and `auth0-nonprod`.

The Render Blueprint in `render.yaml` defines only the application service. It does not create Neon or Upstash resources and does not contain credentials. Existing staging resources must be audited against this target architecture before use.

## Safety gates

1. Use synthetic users, companies, and customer messages only. Never copy production data or backups into staging.
2. Do not reuse production Auth0 clients, client secrets, database credentials, Redis credentials, or API keys.
3. Render automatic deployment is disabled. A service deployment must be a deliberate owner action after reviewing the commit and protected environment variables.
4. Do not put credentials in Git, pull requests, issues, chat, logs, or CI output.
5. The web service receives only the database runtime-role URL. Migration, backup, bootstrap, operator, and retention-worker credentials must remain separate.
6. No paid resource is to be created until the owner has reviewed the provider's current price and explicitly approved the spend.
7. No production environment, domain, database, or secret is modified by this blueprint.
8. Account registration, email verification, MFA, and acceptance of provider terms must be completed by the account owner. Never share passwords or one-time codes in chat.

## 1. Neon PostgreSQL

Target a dedicated staging project in AWS Frankfurt (`aws-eu-central-1`); do not branch from or restore a production database. Current inventory has one Neon project with a default branch named `production` and a child branch named `vandal-staging`. The staging branch was created from its parent (`init_source=parent-data`). Both the parent branch named `production` and the `vandal-staging` branch were inspected without reading row contents: each currently has only the Neon Auth schema, no application tables, and zero rows in `neon_auth.user`, `neon_auth.organization`, `neon_auth.member`, and `neon_auth.session`. No production application records were found in either branch at this audit. Keep staging synthetic-only and repeat this check before introducing any non-test data.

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
- Upstash documents Durable Storage as enabled by default, including on the Free plan; verify it is active for the actual staging database.
- Keep Eviction disabled. Upstash documents this as the default; when the database reaches its size limit, writes are rejected rather than keys being evicted.
- The Free plan has no multi-zone redundancy and does not include daily automated backups. It is acceptable only for synthetic-data staging, not production security state or business-critical data. Paid plans and add-ons have separate pricing; do not upgrade without explicit owner approval.
- Keep Auto Upgrade disabled to prevent unexpected spend. Free tier limits currently include 250 MB and 500,000 commands/month; verify current quotas before use.
- Do not assume that managed Redis exposes native `CONFIG`, AOF, RDB, or `maxmemory-policy` inspection commands. Verify provider-managed settings in the console and preserve evidence.
- Do not widen ACLs merely to make a diagnostic workflow pass.

The application uses Redis for shared token revocation and rate limiting and intentionally fails closed when the revocation store is unavailable.

## 3. Render application service

The Blueprint defines `vandal-business-staging` in Frankfurt on Render's Free plan with automatic deploy disabled. The existing service's latest observed live deploy is commit `fba97d125bed5d084edbbbe564027c4cb7b083e8`, which includes merged workspace UI PRs #107 and #108. Render automatic deployment remains disabled. This confirms the deployed revision only; it does not establish staging acceptance, provider connectivity, authentication, or tenant isolation. Free services are for testing only: they spin down after 15 minutes without inbound traffic, take about a minute to wake, have ephemeral local storage, and may be suspended if they initiate unusually high outbound traffic. They are not suitable for production. See [Render's free-instance limits](https://render.com/docs/free). Do not trigger a deploy until database provenance, runtime credentials, Auth0, Redis, and the staging acceptance gates are verified.

Create a separate OpenAI API project for staging and issue a dedicated API key. Set usage limits/budget alerts before enabling requests; ChatGPT subscriptions do not include API usage. Do not enable paid usage until the owner has reviewed and approved pricing and spending limits.

Enter the following values only through Render's protected environment-variable interface:
- `APP_ENV=staging`;
- `DATABASE_URL`: dedicated Neon staging runtime-role URL with `sslmode=verify-full`;
- `REDIS_URL`: dedicated Upstash TLS URL;
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `OIDC_ALLOWED_CLIENT_IDS`: values from the non-production Auth0 tenant;
- `OPENAI_API_KEY`: a dedicated staging-only secret, required for draft generation and knowledge embeddings. Never reuse a production key;
- `CONVERSATION_RETENTION_DAYS=30` (declared explicitly by the Blueprint).

The `/` health check is liveness only. The first external fetch of `/`, `/app` and `/docs` returned HTTP 503 during an instance restart. After Render logs confirmed startup completed, a fresh fetch successfully returned the `/app` workspace page and `/` returned JSON `status: running`, `version: 0.4.0`; `/docs` returned an empty-content extraction, not a confirmed HTTP failure. The transient 503 recovered. This verifies only the public page shell and liveness endpoint, not authenticated UI flows, database connectivity, Redis readiness, authentication, or tenant isolation.

## 4. Auth0 non-production

Create a new Auth0 Development tenant owned by the project owner. Do not use a production tenant or client. Configure the API and dedicated non-production M2M client using `docs/security/AUTH0_NONPROD_RFC9068_TEST.md`. **Verify that the selected Auth0 plan actually includes or permits M2M token issuance before relying on this flow**; current Auth0 pricing lists M2M Tokens as an add-on on the Professional plan, so do not assume a free tenant supports the required client-credentials test. If it does not, stop and evaluate an alternative OIDC provider before any paid upgrade. The live RFC 9068 workflow uses the separate GitHub Environment `auth0-nonprod`; run it only after the tenant, API, client, variables, and secrets are configured. A skipped test is not a pass.

Account creation, email verification, and any provider-specific approvals must be completed by the owner. Never share passwords, client secrets, or one-time codes in chat.

## 5. Staging acceptance sequence

After the infrastructure and credentials are deliberately provisioned, the acceptance gates are:

1. Verify PostgreSQL TLS 1.2+ and the connected database/project identity.
2. Verify Redis TLS, PING, Durable Storage and disabled Eviction; record that Free tier has no multi-zone redundancy/daily backup.
3. Apply migrations with the migration-only role; verify RLS and tenant boundaries with synthetic tenants.
4. Run the live Auth0 RFC 9068 validation with the dedicated non-production M2M client.
5. Verify the staging OpenAI API key with a minimal, budget-limited request.
6. Provision and run the least-privilege retention worker against synthetic expired data; verify counts-only audit evidence.
7. Perform a backup and restore drill against a disposable isolated staging database. Never restore over the active staging database.
8. Run the full user journey: login, choose company, receive customer message, generate AI decision, employee approval, audit record, retention.

A successful CI workflow or HTTP liveness response is not evidence that these live provider checks have passed. Record the workflow URL, timestamp, tested resource identity (never credentials), and result for each gate.

## 6. First digital-employee conversation (API-only)

The repository now includes an operator dashboard at `/app` with company knowledge, conversation history, integrations and a read-only connected-app assistant. The first staging acceptance journey should use this UI with a short-lived non-production owner token and synthetic company data. Swagger UI at `/docs` remains available for API diagnostics; neither UI availability nor an HTTP 200 response proves end-to-end acceptance.

1. Open `/app` and sign in through the dedicated non-production Auth0 SPA. Never paste access tokens or credentials into GitHub, chat, or issue comments.
2. Select a synthetic staging company and verify company knowledge, conversation history and connected-app cards are scoped to that company.
3. Run a read-only connected-app query using synthetic test data; confirm the assistant retrieves authorized data before answering and cannot perform write actions.
4. Generate a synthetic customer-reply draft and confirm the human-approval boundary (`requires_human_approval: true`, `sent: false`).
5. Verify the decision/audit record and company isolation with a second synthetic tenant. Do not send the draft to a real customer.

A successful UI journey proves only the tested staging path. It does not replace separate TLS, role-boundary, retention, backup/restore, outage and monitoring evidence. Customer-facing autonomous actions remain out of scope.

## Cost and lifecycle

Check current provider pricing, regional availability, quotas, backup retention, and deletion rules before creating resources. Start with the smallest suitable isolated resources, configure spend alerts where available, and remove disposable restore resources after evidence is captured.

## Readiness definition

Staging is not ready until the real Auth0, PostgreSQL, Redis, retention, backup/restore, and end-to-end user journey checks have been executed and evidenced. This blueprint alone does not make the application production-ready.
