# Staging deployment readiness

## Scope

This document describes a non-production Staging environment only. It does
not authorize creation of a cloud project, paid resource, database, identity
provider tenant, or deployment. Staging must be isolated from Production and
must contain synthetic test data only.

## Runtime

- Python 3.11+
- FastAPI application: `app.main:app`
- Start command is defined in the repository-root `railway.json`.
- The hosting platform supplies the listening port through `PORT`.

## Runtime Staging variables

Configure these in the Staging environment only, through the hosting
provider's secret manager:

- `APP_ENV=staging`
- `DATABASE_URL`: PostgreSQL URL using `postgresql+psycopg://`, a dedicated
  non-owner/non-superuser application role with `NOBYPASSRLS`, and
  `sslmode=verify-full` with the provider's trusted CA.
- `REDIS_URL`: dedicated shared Redis endpoint using `rediss://`, trusted
  certificate/hostname verification, and least-privilege credentials.
- `RATE_LIMIT_ENABLED=true` (the application forces limits on in Staging and
  Production even if this variable is mistakenly set to false).
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, and
  `OIDC_ALLOWED_CLIENT_IDS` from the selected IdP sandbox.
- `OPENAI_API_KEY` and optional `OPENAI_MODEL`.

The application process must not receive `MIGRATION_DATABASE_URL`,
`BOOTSTRAP_DATABASE_URL`, or `OPERATOR_DATABASE_URL`.

## One-time operational credentials

- `MIGRATION_DATABASE_URL`: a separate DDL-capable migration role, used only
  by a controlled migration job. Alembic refuses to fall back to
  `DATABASE_URL`. Use `sslmode=verify-full`.
- `BOOTSTRAP_DATABASE_URL`: separately controlled one-time provisioning
  credential used only by the trusted owner-bootstrap CLI. Never place it in
  the API service.
- `OPERATOR_DATABASE_URL`: the dedicated `vandal_operator` credential for
  account enable/disable operations. It has intentionally limited column and
  audit-table privileges despite RLS bypass. Never place it in the API service.

Revoke temporary migration/bootstrap credentials after their tasks. Store all
secrets in the provider's secret manager; never commit them or place them in
build arguments, URLs, logs, or chat.

## Deployment gates

1. Review the complete security PR chain and require current CI evidence for
   each branch. Do not merge or deploy solely because the latest top-level
   integration job passes.
2. Select a provider only after verifying EU region/data residency, DPA and
   subprocessors, actual TLS behavior, Redis eviction/durability guarantees,
   backup retention, restore process, monitoring, and total cost.
3. Create/connect an isolated Staging environment only after explicit approval.
4. Provision a dedicated Staging PostgreSQL database and Redis service only
   after explicit approval. They must have no network path, credentials, or
   shared data with Production.
5. Run Alembic from a controlled job with `MIGRATION_DATABASE_URL`; do not
   give migration credentials to the runtime API.
6. Bootstrap the first owner from a trusted process with
   `BOOTSTRAP_DATABASE_URL`; use synthetic IdP accounts and test companies.
7. Verify real TLS handshakes and deliberate invalid-CA/hostname failures for
   PostgreSQL and Redis. URL validation alone is not proof of negotiated TLS.
8. Verify login, invalid token rejection, logout/replay denial, refresh-token
   behavior, disabled users, employee/admin boundaries, and two-company
   isolation through the actual Staging IdP and restricted PostgreSQL role.
9. Exercise Redis/PostgreSQL outages, concurrency, migration recovery, backup
   restoration, secret rotation, audit access, and operational alerts.
10. Treat Staging/Production migrations as forward-only. CI may exercise Alembic
    downgrade only on disposable databases; production downgrade can disable
    RLS, remove audit/invitation data, or remove account token cutoffs. Use a
    reviewed forward-fix or a verified backup restore, never routine downgrade.
11. Keep Production disconnected until a separate release recommendation and
    explicit approval are provided.

## Redis security-state requirements

The Redis store contains both distributed rate-limit counters and per-token
revocation records. Revocation entries are security state, not disposable
cache data. The selected service must provide a no-eviction policy, suitable
persistence/HA for the access-token lifetime, memory-capacity alerts, and a
tested recovery process. A separate logical Redis database alone does not
protect revocation entries from instance-wide memory eviction. If the chosen
provider cannot demonstrate these guarantees, it is not acceptable for the
revocation store without a separately reviewed alternative.

## Current limitations

- No Staging or Production environment has been provisioned.
- No live IdP sandbox, hosted PostgreSQL/Redis connection, TLS handshake,
  backup restore, or provider-side session revocation has been verified.
- PostgreSQL RLS, audited membership/invitation flows, distributed rate
  limiting, token revocation, and PostgreSQL/Redis integration tests exist in
  the repository; CI evidence does not certify their behavior on a hosted
  provider.
- Client IP rate limiting currently uses the direct peer address and does not
  trust forwarded headers. A trusted-proxy configuration must be designed and
  tested before public exposure.
- Dependency ranges are not yet a reproducible hash-locked build. CI performs
  vulnerability auditing, but a release build should use a reviewed lockfile.

## TLS-compatible infrastructure options (not yet selected)

The application requires PostgreSQL `sslmode=verify-full` and Redis
`rediss://` with certificate and hostname verification in Staging/Production.
A successful encrypted connection using a weaker mode is insufficient.

- **Render application + Neon PostgreSQL + Upstash Redis** is a candidate only
  if each service is placed in Frankfurt and the application connects to
  Neon's external TLS endpoint. Neon supports `sslmode=verify-full`; Upstash
  supports TLS and ACLs. The Redis no-eviction/durability requirements above
  still need explicit provider evidence.
- **Do not use Render's internal Render Postgres URL** with the current strict
  database policy: its documented internal self-signed certificates do not
  support `verify-ca` or `verify-full`. Its external URL documents
  `sslmode=require`, which is also below VANDAL's current requirement.
- Railway remains a separate candidate. Its actual PostgreSQL/Redis TLS modes,
  CA verification, region availability, Redis eviction/durability, backup and
  restore guarantees, and complete monthly cost must be validated before
  selection.

This is an architecture assessment, not provider approval. No accounts,
databases, Redis instances, paid plans, secrets, or deployments are created by
this document.
