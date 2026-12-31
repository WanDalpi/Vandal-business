# Isolated staging provisioning runbook — Frankfurt

Status as of 2026-12-30: the operator workspace UI and assistant input limit fix are merged to `main`. A separate Neon staging project has now been created and verified in Frankfurt; Render deployment and live staging acceptance remain on hold until credentials, provider controls, and synthetic-only data gates are verified.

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
2. Before any staging migration or live infrastructure validation, independently verify the exact Neon project and branch in the provider console. Confirm that the branch has no production-derived parent, no copied production data, and only synthetic staging records. Only then set the protected GitHub Environment variable `STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED=true`. The workflows fail closed when this attestation is missing. This is an operator attestation, not an automated proof of data provenance.
3. Do not reuse production Auth0 clients, client secrets, database credentials, Redis credentials, or API keys.
4. Render automatic deployment is disabled. A service deployment must be a deliberate owner action after reviewing the commit and protected environment variables.
5. Do not put credentials in Git, pull requests, issues, chat, logs, or CI output.
6. The web service receives only the database runtime-role URL. Migration, backup, bootstrap, operator, and retention-worker credentials must remain separate.
7. No paid resource is to be created until the owner has reviewed the provider's current price and explicitly approved the spend.
8. No production environment, domain, database, or secret is modified by this blueprint.
8. Account registration, email verification, MFA, and acceptance of provider terms must be completed by the account owner. Never share passwords or one-time codes in chat.

## 1. Neon PostgreSQL

A separate Neon project was created on 2026-12-30 in AWS Frankfurt (`aws-eu-central-1`): project `vandal-business-staging` (ID `purple-shape-35373626`), with default branch `main` (ID `br-young-violet-bgmk58n1`). The branch has no parent, its initial database structure contains only the `public` schema (no application tables), and its usage counters were zero immediately after creation. This project is independent of the legacy project.

The legacy project `my-neon-project` (ID `restless-scene-52519717`) still contains a default branch named `production` and a child branch named `vandal-staging` (ID `br-damp-surf-bhxisfep`) created from its parent. Treat that legacy staging branch as quarantined: do not connect the application to it, modify it, delete it, or copy data from it as part of this work. No production data is to be copied into the new project. Keep the new project synthetic-only.

Use separate least-privilege roles:
- runtime role for the API, with RLS enforced and no superuser or `BYPASSRLS`;
- migration role for reviewed Alembic migrations only;
- dedicated retention-worker role after the retention migration is reviewed;
- separate backup/restore operator role for the isolated recovery drill.

Use the provider's TLS-enabled connection string and require `sslmode=verify-full`. The application URL must use `postgresql+psycopg://`.

Before the first app start, verify the project identity and role, enable the preinstalled `vector` extension once as the database owner, then apply reviewed migrations with the manual GitHub Actions workflow `.github/workflows/staging-database-migrations.yml`. That workflow must use the `staging` environment, the `STAGING_MIGRATION_DATABASE_URL` secret, and the protected `STAGING_NEON_PROJECT_ID` / `STAGING_NEON_BRANCH_ID` variables. It fails closed unless the live connection is the exact `vandal` database on the dedicated project/branch, uses `vandal_migrator`, and negotiates TLS 1.2+ with `sslmode=verify-full`. Verify the resulting Alembic revision. Never run schema migrations automatically at web-service startup.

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

The Blueprint defines `vandal-business-staging` in Frankfurt on Render's Free plan with automatic deploy disabled. The existing service is present, but its latest live deploy is still commit `81c7616`; it has not yet deployed the workspace UI from `main`. Free services are for testing only: they spin down after 15 minutes without inbound traffic, take about a minute to wake, have ephemeral local storage, and may be suspended if they initiate unusually high outbound traffic. They are not suitable for production. See [Render's free-instance limits](https://render.com/docs/free). Do not trigger a deploy until database provenance, runtime credentials, Auth0, Redis, and the staging acceptance gates are verified.

Create a separate OpenAI API project for staging and issue a dedicated API key. Set usage limits/budget alerts before enabling requests; ChatGPT subscriptions do not include API usage. Do not enable paid usage until the owner has reviewed and approved pricing and spending limits.

Configure the verifier's non-secret hostname pins in the protected GitHub Environment named `staging`:
- `vars.STAGING_DATABASE_HOST`: hostname-only pin for the dedicated staging Neon endpoint, independently checked against the Neon console;
- `vars.STAGING_REDIS_HOST`: hostname-only pin for the dedicated staging Upstash endpoint, independently checked against the Upstash console.

The read-only verifier refuses to connect unless runtime PostgreSQL, migration PostgreSQL, and Redis URLs all match these pins. The pins are defense in depth, not proof of provider resource ownership; verify the exact project/database identities in the provider consoles before setting them or running the workflow.

Set `vars.STAGING_REDIS_DURABILITY_ATTESTED=true` only after independently verifying Durable Storage is enabled and Eviction and Auto Upgrade are disabled in the staging Upstash console. This is an explicit operator attestation, not an automated proof of those provider settings.

Enter the following values only through Render's protected environment-variable interface:
- `APP_ENV=staging`;
- `DATABASE_URL`: dedicated Neon staging runtime-role URL with `sslmode=verify-full`;
- `REDIS_URL`: dedicated Upstash TLS URL;
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `OIDC_ALLOWED_CLIENT_IDS`: values from the non-production Auth0 tenant;
- `OPENAI_API_KEY`: a dedicated staging-only secret, required for draft generation and knowledge embeddings. Never reuse a production key;
- `CONVERSATION_RETENTION_DAYS=30` (declared explicitly by the Blueprint).

The `/` health check is liveness only. It does not prove database connectivity, Redis readiness, authentication, or tenant isolation.

## 4. Auth0 non-production

Create a new Auth0 Development tenant owned by the project owner. Do not use a production tenant or client. Configure the API and dedicated non-production M2M client using `docs/security/AUTH0_NONPROD_RFC9068_TEST.md`. **Verify that the selected Auth0 plan actually includes or permits M2M token issuance before relying on this flow**; current Auth0 pricing lists M2M Tokens as an add-on on the Professional plan, so do not assume a free tenant supports the required client-credentials test. If it does not, stop and evaluate an alternative OIDC provider before any paid upgrade. The live RFC 9068 workflow uses the separate GitHub Environment `auth0-nonprod`; run it only after the tenant, API, client, variables, and secrets are configured. A skipped test is not a pass.

Account creation, email verification, and any provider-specific approvals must be completed by the owner. Never share passwords, client secrets, or one-time codes in chat.

## 5. Staging acceptance sequence

After the infrastructure and credentials are deliberately provisioned, the acceptance gates are:

1. Verify PostgreSQL TLS 1.2+ and query the Neon-provided `current_setting('neon.project_id')` and `current_setting('neon.branch_id')` values on both runtime and migration connections; require exact matches to the protected GitHub Environment variables `STAGING_NEON_PROJECT_ID` and `STAGING_NEON_BRANCH_ID`.
2. Verify Redis TLS, PING, Durable Storage and disabled Eviction; record that Free tier has no multi-zone redundancy/daily backup.
3. Apply migrations with the migration-only role; verify RLS and tenant boundaries with synthetic tenants.
4. Run the live Auth0 RFC 9068 validation with the dedicated non-production M2M client.
5. Verify the staging OpenAI API key with a minimal, budget-limited request.
6. Provision and run the least-privilege retention worker against synthetic expired data; verify counts-only audit evidence.
7. Perform a backup and restore drill against a disposable isolated staging database. Never restore over the active staging database.
8. Run the full user journey: login, choose company, receive customer message, generate AI decision, employee approval, audit record, retention.

A successful CI workflow or HTTP liveness response is not evidence that these live provider checks have passed. Record the workflow URL, timestamp, tested resource identity (never credentials), and result for each gate.

## 6. First digital-employee conversation (API-only)

The repository currently provides a FastAPI backend; it does not yet include a customer-facing web chat or operator dashboard. The first live conversation is therefore an API acceptance test through FastAPI Swagger UI at `/docs` on the staging service, using a short-lived non-production access token for a provisioned staging owner and a synthetic company.

1. Open `/docs` and authorize with the staging bearer token. Never paste the token into GitHub, chat, or issue comments.
2. Call `POST /api/draft-reply` with a synthetic German customer message, `reply_language: "de"`, and `operator_language: "pl"`. Use the company ID returned by the authorized staging company endpoint when required.
3. Confirm the response includes a German `suggested_reply`, Polish `understanding` and `operator_note`, any `missing_information` and `risk_flags`, and `requires_human_approval: true` with `sent: false`.
4. Verify the decision/audit record and company isolation with a second synthetic tenant. Do not send the draft to a real customer.

A successful Swagger request proves the first API conversation only. A polished operator dashboard and customer-facing chat UI are a separate product milestone and must be designed and security-reviewed before being exposed.

## Cost and lifecycle

Check current provider pricing, regional availability, quotas, backup retention, and deletion rules before creating resources. Start with the smallest suitable isolated resources, configure spend alerts where available, and remove disposable restore resources after evidence is captured.

## Readiness definition

Staging is not ready until the real Auth0, PostgreSQL, Redis, retention, backup/restore, and end-to-end user journey checks have been executed and evidenced. This blueprint alone does not make the application production-ready.
