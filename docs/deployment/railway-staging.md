# Railway staging deployment

## Scope

This configuration is for a non-production Railway Staging service only.
It does not create a Railway project, connect a GitHub repository, provision a
database, configure an identity provider, or deploy the application.

## Runtime

- Python 3.11+
- FastAPI application: `app.main:app`
- Start command is defined in the repository-root `railway.json`.
- Railway supplies the listening port through `PORT`.

## Required Staging variables

Configure these in Railway's Staging environment only, using the Railway
variable manager (never commit their values):

- `OPENAI_API_KEY`
- `DATABASE_URL` (PostgreSQL connection using the `postgresql+psycopg://` driver; provision only after explicit approval)
- `OPENAI_MODEL` (optional; application default may be used)
- `OIDC_ISSUER`
- `OIDC_AUDIENCE`
- `OIDC_JWKS_URL`
- `OIDC_ALLOWED_CLIENT_IDS` (comma-separated allowlist of approved VANDAL client IDs)

Use the exact issuer and JWKS URL from the identity provider's OIDC discovery
document. Require HTTPS. Configure the provider to issue RFC 9068 JWT access
tokens with `typ=at+jwt` (or `application/at+jwt`); the generic `typ=JWT`
profile is intentionally rejected by the hardened verifier. The API audience
must be distinct from every allowed client ID. Do not copy production
credentials into Staging.

## Deployment gates

1. Complete and review OIDC token hardening, database-backed account lifecycle,
   server-side roles/permissions, and cross-tenant isolation tests. Review and
   merge the security and Railway changes through GitHub pull requests only
   after all required CI checks and security review pass.
2. Create/connect a Railway Staging environment manually.
3. Provision a dedicated Staging PostgreSQL database only after explicit approval;
   configure `DATABASE_URL` in the Railway secret manager with
   `sslmode=verify-full` and a trusted CA bundle. Do not weaken this to `require`
   to accommodate a hosting provider's internal database endpoint.
4. Configure `REDIS_URL` only after explicit approval. Staging/Production must
   use `rediss://` with certificate and hostname verification; configure a
   dedicated Redis database and least-privilege credentials/ACLs.
5. Run `alembic upgrade head` before starting the API, then create the initial owner
   through the trusted bootstrap CLI from a controlled admin environment. Never
   put secrets in GitHub files, build arguments, URLs, or chat.
6. Deploy only the Staging branch after the deployment owner explicitly
   approves the first deployment.
7. Verify the public health endpoint, valid and invalid access-token behavior,
   authorization boundaries, cross-tenant denial, provider outage behavior,
   and application logs using synthetic test accounts and data.
8. Keep Production disconnected/disabled until a separate explicit approval.

## Current limitations

- The repository contains the initial PostgreSQL identity/company/membership schema, but no hosted database has been provisioned.
- PostgreSQL Row-Level Security, invitation and membership-management workflows, rate limiting, audit events, backup/restore drills, and operational monitoring remain incomplete.
- The root health endpoint is intentionally minimal and must not expose
  configuration or secrets.
- Railway Free quotas and current billing rules must be verified in the
  Railway dashboard before connecting a service. Do not enable paid usage or
  add a payment method without explicit approval.

## TLS-compatible infrastructure options (not yet selected)

The application transport policy requires PostgreSQL `sslmode=verify-full` and Redis `rediss://` with certificate and hostname verification in Staging/Production. Provider choice must satisfy those exact settings; a successful encrypted connection using a weaker mode is not sufficient.

- **Render application + Neon PostgreSQL + Upstash Redis** is technically viable when all services are placed in Frankfurt and the application connects to Neon through its external TLS endpoint. Neon supports and recommends `sslmode=verify-full` and offers the AWS Europe (Frankfurt) region. Upstash Redis supports TLS by default, Redis ACLs, and a Frankfurt region.
- **Do not use Render's internal Render Postgres URL** with the current strict database policy: Render documents that its internal self-signed certificates do not support `verify-ca` or `verify-full`. Render's external URL only documents `sslmode=require`, which is also below VANDAL's current requirement. If Render hosts the app, use Neon (or another provider that passes live `verify-full` tests) rather than Render Postgres.
- Railway remains a separate candidate. Its actual PostgreSQL/Redis TLS modes, CA verification, region availability, backup/restore guarantees, and complete monthly cost must be validated before selection.

This is an architecture constraint, not a provider approval. No accounts, databases, Redis instances, paid plans, or deployments are created by this document. Confirm provider DPA/subprocessors, backup region, retention, recovery procedure, and data residency before Staging approval.
