# Isolated staging provisioning and acceptance runbook — Frankfurt

**Status snapshot: 2026-12-28.** Staging infrastructure has been provisioned in provider accounts, but the environment is not yet accepted. This file is both the provisioning reference and the live acceptance checklist. A resource existing is not proof that its security controls or application integration have passed.

## Current observed staging state

- **Render:** a dedicated `vandal-business-staging-803u` service exists in Frankfurt on the Free plan. Automatic deployment is disabled. The deployed revision was previously observed at `81c7616`, behind current `main` (`e65c247e7fc58ca227f232c3578a6a25b61066a6`). The root endpoint returned HTTP 200, which proves liveness only.
- **Neon:** a dedicated staging branch `vandal-staging` and database `neondb` exist. A dedicated migration role `vandal_migrator` is used for schema changes. Latest live TLS/role validation against current code remains unconfirmed.
- **Upstash:** a dedicated staging Redis endpoint exists. The application must use its TLS `rediss://` endpoint, not the REST endpoint. Live TLS and provider durability/eviction evidence remain outstanding.
- **Auth0 and connected providers:** the repository contains the Auth0 SPA dashboard and Google Workspace/Microsoft 365 connection flows. Full live non-production sign-in, consent, token lifecycle and provider data retrieval have not yet been accepted.
- **Retention:** the scheduled workflow is in the repository, but a prior run failed because the GitHub Actions `staging` Environment did not have `RETENTION_DATABASE_URL` configured. Automatic retention is not verified.
- **Deployment:** no current-main staging deployment is claimed. No production deployment is claimed.

## Target architecture

- Application: dedicated Render web service in Frankfurt.
- Database: dedicated Neon PostgreSQL staging branch in AWS Frankfurt (`aws-eu-central-1`).
- Cache and rate limiting: dedicated Upstash Redis database in Frankfurt, using TLS.
- Identity: Auth0 non-production tenant and dedicated API/client.
- AI: dedicated OpenAI API project/key for staging, with usage limits and budget alerts where available.
- CI secrets: separate GitHub Actions Environments, including `staging` and `auth0-nonprod`.

The Render Blueprint in `render.yaml` defines only the application service. It does not create Neon or Upstash resources and does not contain credentials.

## Safety gates

1. Use synthetic users, companies, and customer messages only. Never copy production data or backups into staging.
2. Do not reuse production Auth0 clients, client secrets, database credentials, Redis credentials, or API keys.
3. Render automatic deployment remains disabled. A service deployment must be a deliberate owner action after reviewing the commit and protected environment variables.
4. Do not put credentials in Git, pull requests, issues, chat, logs, or CI output.
5. The web service receives only the database runtime-role URL. Migration, backup, bootstrap, operator, and retention-worker credentials must remain separate.
6. No paid resource is to be created until the owner has reviewed the provider's current price and explicitly approved the spend.
7. No production environment, domain, database, or secret is modified by this runbook.
8. Account registration, email verification, MFA, and acceptance of provider terms must be completed by the account owner. Never share passwords or one-time codes in chat.

## 1. Neon PostgreSQL

Use the dedicated staging project/branch only. Do not branch from or restore a production database.

Use separate least-privilege roles:
- runtime role for the API, with RLS enforced and no superuser or `BYPASSRLS`;
- migration role for reviewed Alembic migrations only;
- dedicated retention-worker role after the retention migration is reviewed;
- separate backup/restore operator role for the isolated recovery drill.

Use the provider's TLS-enabled connection string and require `sslmode=verify-full`. The application URL must use `postgresql+psycopg://`.

Before the first app start, verify the project identity and role, apply reviewed migrations from a trusted operator environment, and verify the resulting Alembic revision. Never run schema migrations automatically at web-service startup.

**TLS verification note:** Neon terminates TLS at its proxy. A server-side `pg_stat_ssl.ssl=false` observation can therefore be expected and is not sufficient to conclude that the client connection is plaintext. Verify client-side psycopg `pgconn.ssl_in_use`, `sslmode=verify-full`, certificate/hostname validation and an explicit minimum TLS version. Record the negotiated protocol/cipher from the client connection where available. Do not downgrade to `sslmode=require`.

A recent live check observed TLS in use but did not reliably expose the negotiated protocol/cipher. Re-run the check against the current code and record the result before staging acceptance.

## 2. Upstash Redis

Use the dedicated staging Redis database only. Do not share a production or unrelated application database.

- Use the TLS endpoint (`rediss://`) with certificate and hostname verification.
- Use a dedicated credential and the minimum command permissions required by the app.
- Verify provider-managed Durable Storage is active for the actual staging database.
- Verify Eviction is disabled; when the database reaches its size limit, writes should be rejected rather than keys being evicted.
- The Free plan has no multi-zone redundancy and does not include daily automated backups. It is acceptable only for synthetic-data staging, not production security state or business-critical data.
- Keep Auto Upgrade disabled to prevent unexpected spend.
- Do not assume that managed Redis exposes native `CONFIG`, AOF, RDB, or `maxmemory-policy` inspection commands. Verify provider-managed settings in the console and preserve evidence.
- Do not widen ACLs merely to make a diagnostic workflow pass.

The application uses Redis for shared token revocation and rate limiting and intentionally fails closed when the revocation store is unavailable.

## 3. Render application service

The existing staging service is on Render's Free plan in Frankfurt, with automatic deploy disabled. Free services are for testing only: they spin down after inactivity, have ephemeral local storage, and are not suitable for production. See [Render's free-instance limits](https://render.com/docs/free).

Before any deliberate staging deployment:
1. Confirm all required CI checks are green for the exact commit.
2. Review the diff and migration plan.
3. Confirm protected environment variables reference staging-only resources.
4. Deploy the reviewed commit manually.
5. Verify the deployed commit SHA; do not infer it from a successful health check.

The `/` health check is liveness only. It does not prove database connectivity, Redis readiness, authentication, or tenant isolation.

Enter protected values only through Render's environment-variable interface:
- `APP_ENV=staging`;
- `DATABASE_URL`: dedicated Neon staging runtime-role URL with `sslmode=verify-full`;
- `REDIS_URL`: dedicated Upstash TLS URL;
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `OIDC_ALLOWED_CLIENT_IDS`: values from the non-production Auth0 tenant;
- `OPENAI_API_KEY`: a dedicated staging-only secret, required for draft generation and knowledge embeddings. Never reuse a production key;
- `CONVERSATION_RETENTION_DAYS=30` (declared explicitly by the Blueprint).

Do not enable paid API usage until the owner has reviewed and approved pricing and spending limits.

## 4. Auth0 non-production and connected providers

Use a non-production Auth0 tenant, API and dedicated SPA/M2M clients. Do not use a production tenant or client. Configure the API and dedicated non-production M2M client using `docs/security/AUTH0_NONPROD_RFC9068_TEST.md`.

Verify that the selected Auth0 plan actually includes or permits M2M token issuance before relying on this flow. If it does not, stop and evaluate an alternative OIDC provider before any paid upgrade.

For the web UI:
- Configure a dedicated Auth0 Single Page Application.
- Set `VANDAL_PUBLIC_CLIENT_ID` and add that public client ID to `OIDC_ALLOWED_CLIENT_IDS`.
- Never expose a client secret to the browser.
- Validate callback/logout URLs and allowed origins for the exact staging hostname.

For Google Workspace and Microsoft 365:
- Use dedicated non-production app registrations and minimum read-only scopes.
- Verify consent, encrypted credential storage, account selection and tenant-scoped read-only retrieval.
- Provider-side browser session and grant revocation are separate from deleting local VANDAL credentials; do not claim provider-side revocation unless it has been tested.

Account creation, email verification, and provider-specific approvals must be completed by the owner. Never share passwords, client secrets, or one-time codes in chat.

## 5. Retention worker

The scheduled workflow `.github/workflows/scheduled-retention.yml` runs daily at 02:17 UTC and supports manual dispatch. Configure the GitHub Actions Environment named `staging` with the dedicated secret `RETENTION_DATABASE_URL` as described in [scheduled retention](SCHEDULED_RETENTION.md).

A previous run failed because that secret was missing. Do not place the URL or password in repository variables, workflow YAML, logs, issues or chat. Provision the dedicated database role first, store the credential only in the GitHub Environment secret manager, then run the workflow manually and inspect aggregate counts and audit rows.

The available GitHub connector cannot dispatch this workflow. The repository owner must start it from the GitHub Actions UI after the secret is configured securely.

Until a successful run with real staging credentials and audit evidence exists, automatic deletion is not considered operationally verified.

## 6. Staging acceptance sequence

After the infrastructure and credentials are configured, complete and record each gate:

1. Verify PostgreSQL TLS 1.2+ from the client, database/project identity, role memberships and restricted privileges.
2. Verify Redis TLS, PING, Durable Storage, disabled Eviction and the provider's backup/redundancy limits.
3. Apply migrations with the migration-only role; verify RLS and tenant boundaries with synthetic tenants.
4. Run live Auth0 RFC 9068 validation with the dedicated non-production M2M client.
5. Verify the staging OpenAI API key with a minimal, budget-limited request.
6. Provision and run the least-privilege retention worker against synthetic expired data; verify counts-only audit evidence.
7. Perform a backup and restore drill against a disposable isolated staging database. Never restore over the active staging database.
8. Deploy a reviewed current commit deliberately and verify its exact deployed SHA.
9. Run the full web journey: Auth0 login, company selection, Google/Microsoft consent, read-only connected-app retrieval, knowledge retrieval, draft generation, human review boundary and audit record.
10. Verify two-tenant isolation, logout/revocation, provider token lifecycle, Redis/PostgreSQL outages, concurrency and migration recovery.
11. Confirm monitoring, alerting, secret rotation and operational runbooks.

A successful CI workflow or HTTP liveness response is not evidence that these live provider checks have passed. Record the workflow URL, timestamp, tested resource identity (never credentials), and result for each gate.

## 7. First digital-employee conversation

The repository now includes a same-origin operator dashboard at `/app`; it is no longer API-only. However, the hosted dashboard and provider journey are not accepted until a reviewed current commit is deployed to staging and the complete synthetic-data journey is evidenced.

The backend draft endpoint remains available through FastAPI Swagger UI at `/docs`. Use a short-lived non-production access token for a provisioned staging owner and a synthetic company only.

1. Authorize with the staging bearer token. Never paste the token into GitHub, chat, or issue comments.
2. Call `POST /api/draft-reply` with a synthetic German customer message, `reply_language: "de"`, and `operator_language: "pl"`.
3. Confirm the response includes the localized suggested reply and operator explanation, any missing-information/risk flags, `requires_human_approval: true` and `sent: false`.
4. Verify the decision/audit record and company isolation with a second synthetic tenant. Do not send the draft to a real customer.

A successful API request proves only that API journey. It does not prove the full connected-app dashboard, provider lifecycle or production readiness.

## Cost and lifecycle

Check current provider pricing, regional availability, quotas, backup retention, and deletion rules before creating or upgrading resources. Start with the smallest suitable isolated resources, configure spend alerts where available, and remove disposable restore resources after evidence is captured. No paid resource or upgrade is authorized by this runbook.

## Readiness definition

Staging is not ready until the real Auth0, PostgreSQL, Redis, retention, backup/restore, and end-to-end user journey checks have been executed and evidenced. The currently deployed Render revision is behind main. This runbook does not authorize or perform a deployment. Production readiness is not claimed.
