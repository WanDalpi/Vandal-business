# VANDAL BUSINESS

VANDAL is a multilingual digital employee for business workflows. It prepares structured customer-reply drafts for a human operator; it does not autonomously send messages or perform external actions.

## Current backend capability

- FastAPI API with strict request/response validation.
- OIDC access-token verification pinned to RS256, trusted JWKS, exact issuer/API audience, RFC 9068 token profile, and an approved OAuth client-ID allowlist.
- Internal identity keyed by exact `(iss, sub)`; disabled accounts and tokens predating account-status changes are rejected.
- Server-managed owner/admin/employee memberships and company-scoped authorization.
- PostgreSQL Row-Level Security (RLS) on tenant, invitation, audit and identity tables; dedicated application, migration, bootstrap and operator credentials.
- Append-only company and operator audit records, hashed one-time invitations, and shared Redis-backed rate limiting and per-token revocation.
- Deployment guardrails require PostgreSQL `sslmode=verify-full` and Redis `rediss://` in Staging/Production.
- Generated drafts always require human approval; responses include `requires_human_approval: true` and `sent: false`.

## Technology

- Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x, psycopg 3 and Alembic.
- PyJWT with cryptographic signature verification.
- PostgreSQL with RLS and Redis 7+.
- OpenAI Responses API for draft generation.

## Local development

Install dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Start local PostgreSQL and Redis, then copy `.env.example` to an untracked `.env` and configure:

- `APP_ENV=development`.
- `DATABASE_URL`: runtime connection for a dedicated non-owner, non-superuser role with `NOBYPASSRLS`.
- `MIGRATION_DATABASE_URL`: supply only to a trusted Alembic job as a separate DDL-capable credential. Alembic refuses to use `DATABASE_URL`; do not store this URL in the runtime `.env` file or inject it into the API process.
- `REDIS_URL`: shared Redis for distributed rate limiting and token revocation. Local development uses `redis://localhost`; Staging/Production require `rediss://` with certificate and hostname verification.
- `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, and `OIDC_ALLOWED_CLIENT_IDS`: values from the chosen identity provider.
- `OPENAI_API_KEY` and `OPENAI_MODEL` for draft generation.

Production images should install only `requirements.txt`; local development and CI use `requirements-dev.txt`, which includes the runtime set plus patched test tooling. Never commit connection URLs, API keys, or credentials. In Staging/Production, PostgreSQL must use `sslmode=verify-full` and Redis must use `rediss://`; the application rejects weaker transport configuration. Local development may use loopback plaintext services.

Load the local environment file into the shell before running Alembic or the API (the application does not automatically load `.env`):

```bash
set -a
. ./.env
set +a
```

Run migrations using a separate DDL-capable credential. Supply it only to
the migration process, not the API process:

```bash
APP_ENV=development MIGRATION_DATABASE_URL='postgresql+psycopg://vandal_migrator:...@localhost:5432/vandal' alembic upgrade head
```

For Staging/Production, set `APP_ENV=staging` or `APP_ENV=production` and
include `?sslmode=verify-full` in the migration URL.

Create the first company owner only from a trusted one-time provisioning process with `APP_ENV=staging` or `APP_ENV=production` and a separate `BOOTSTRAP_DATABASE_URL`. Do not put that credential in the runtime `.env` file. The command requires interactive confirmation, serializes concurrent bootstrap attempts, uses the exact issuer and subject from the IdP admin console, and refuses to run once any user exists:

```bash
APP_ENV=staging BOOTSTRAP_DATABASE_URL='postgresql+psycopg://vandal_bootstrap:...@db-host/vandal?sslmode=verify-full' python -m app.admin.bootstrap_owner \
  --issuer "https://YOUR_TENANT/" \
  --subject "YOUR-EXACT-OIDC-SUBJECT" \
  --company-name "Your Company GmbH" \
  --industry "Your industry"
```

Do not expose `MIGRATION_DATABASE_URL`, `BOOTSTRAP_DATABASE_URL`, or `OPERATOR_DATABASE_URL` to the running API. Run account lifecycle operations with `APP_ENV=staging` or `APP_ENV=production` and a separate `OPERATOR_DATABASE_URL`. See [database setup](app/db/README.md) and [transport security](docs/TRANSPORT_SECURITY.md).

For trusted account lifecycle operations, use a separate operator credential
only for the CLI (never the API process):

```bash
APP_ENV=staging OPERATOR_DATABASE_URL='postgresql+psycopg://vandal_operator:...@db-host/vandal?sslmode=verify-full' \
python -m app.admin.manage_account \
  --user-id 'EXACT-USER-UUID' \
  --action disable \
  --reason-code security_review \
  --reason 'Access temporarily suspended after security review'
```

Start the API:

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for local API documentation.

## API

### `POST /api/draft-reply`

```json
{
  "customer_message": "Guten Tag, wann kommt mein Monteur?",
  "customer_language": "de",
  "reply_language": "de",
  "operator_language": "pl",
  "company_id": "OPTIONAL-UUID-WHEN-USER-HAS-MULTIPLE-COMPANIES"
}
```

When a user has exactly one active company membership, the server resolves it automatically. If there are multiple active memberships, `company_id` is required and must match an active server-side membership. Company facts, roles and permissions are never trusted from the request.

### Identity and company endpoints

- `POST /api/auth/logout`: revoke the presented access token in the shared Redis denylist.
- `GET /api/companies/{company_id}`: read the authorized company profile.
- `GET /api/companies/{company_id}/members`: owner/admin only.
- Company invitation, membership and audit endpoints are protected by OIDC, server-side role checks and PostgreSQL tenant policies.

## Authorization and tenant boundaries

- External identity maps to an internal user by exact `(iss, sub)`; email is mutable metadata, not an identity key.
- There is no public self-registration. New users are provisioned through verified invitations or the trusted first-owner bootstrap.
- Active company membership is required for every company-scoped route. A foreign company ID returns a non-enumerating 404.
- Owner/admin/employee permissions are checked in application code; PostgreSQL RLS adds a separate tenant boundary.
- PostgreSQL transaction-local context is set only after verified identity and membership resolution.
- The runtime database role must not own protected tables, be superuser, or have `BYPASSRLS`.
- Shared Redis is used for distributed rate limiting and per-token revocation. Protected authentication fails closed if the revocation store is unavailable.
- Account-wide `token_valid_after` and per-token `(iss, jti)` revocation are independent controls. IdP browser sessions and refresh-token grants still require separate provider-side revocation.

## Tests and validation

```bash
python -m compileall -q app alembic
python -m pytest -q
```

GitHub Actions uses disposable PostgreSQL 16 and Redis 7 services. The PostgreSQL suite checks restricted migration/application/operator roles, forced RLS, tenant isolation, migrations and audit protections. A two-tenant end-to-end test exercises OIDC verification, real PostgreSQL RLS, pooled request context, Redis-backed logout and token replay denial together. Redis integration tests exercise distributed rate limiting, token revocation, TTL, concurrency and fail-closed behavior. CI also runs Python dependency vulnerability auditing. Unit tests use isolated SQLite fixtures for application-level behavior.

CI does not prove a real identity-provider tenant, hosted TLS handshake, provider backup/restore, production monitoring, or a full end-to-end staging deployment.

## Product foundation and web app

The company knowledge foundation uses PostgreSQL with pgvector. Authenticated owners/admins can manage company knowledge documents and versions, including supported text/PDF/DOCX uploads; active company members can retrieve relevant chunks within their authorized company. Documents, files and chunks are tenant-scoped with forced PostgreSQL RLS. Retrieved chunks are supplied to draft generation as untrusted reference material and returned with source metadata for operator review. OCR, URL crawling and general internet search remain out of scope. See [knowledge architecture](docs/KNOWLEDGE_BASE.md).

The same-origin dashboard is served at `/app`. It includes Auth0 SPA sign-in, a company selector, Google Workspace and Microsoft 365 connection cards, and a read-only “Ask VANDAL” panel for company owners/admins. The connected-app agent uses a bounded Responses API tool loop and a policy-enforced read-only broker; it must retrieve connected-app data before answering. Connected messages, files and tool results are untrusted input. Write actions and automatic message sending are out of scope.

Before using the browser UI, configure a dedicated Auth0 Single Page Application and set `VANDAL_PUBLIC_CLIENT_ID`. Add that public Client ID to `OIDC_ALLOWED_CLIENT_IDS`; never expose a client secret to the browser. See [VANDAL web app setup](docs/VANDAL_WEB_APP_SETUP.md), [tool broker safety](docs/VANDAL_TOOL_BROKER.md) and [Responses orchestration](docs/VANDAL_RESPONSES_ORCHESTRATION.md).

The latest observed Render deploy matches current `main` (`fba97d125bed5d084edbbbe564027c4cb7b083e8`), and the public `/app` shell and `/` liveness endpoint responded after a transient instance restart. This does not establish staging acceptance. Live Auth0 SPA and Google/Microsoft provider credentials still require end-to-end staging validation.

## Current project and release status

**Status snapshot: 2026-12-28.** The authoritative checklist, known blockers and next steps are maintained in [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

- Current `main` and latest observed Render deploy: `fba97d125bed5d084edbbbe564027c4cb7b083e8`.
- Recent merged work includes security/documentation and dependency changes (#102, #103, #104, #69), the operator workspace UI (#107), and the assistant input-limit fix (#108).
- On the current main commit, the tests and CodeQL workflows completed successfully. The Auth0 bridge-container workflow last passed on the preceding main commit; this is repository CI evidence only.
- Dependabot PRs #72, #74, #75, #76 and #77 have passing tests/CodeQL on their current heads, but their base is the preceding main commit and they need refreshing against the latest main before merge.
- Staging resources exist: Neon PostgreSQL staging branch, Upstash Redis staging database and a Render Free Frankfurt service. Render automatic deployment remains disabled; the latest observed live deploy is the current main commit, which includes the workspace UI. Its root health endpoint is only a liveness check.
- Latest live verification of PostgreSQL/Redis TLS, role boundaries, Auth0 provider flows, retention worker, restore, monitoring and the full UI journey is not complete. The staging retention workflow still needs its dedicated GitHub Environment secret and a successful manual/scheduled run.
- No production deployment is approved or claimed. No paid resources or spend are authorized by this documentation change.

A green CI run validates repository changes, not a deployed service. Production readiness is not claimed. See [staging provisioning and acceptance gates](docs/STAGING_PROVISIONING.md) and [scheduled retention](docs/SCHEDULED_RETENTION.md).

## Review and deployment boundary

Do not deploy merely because CI is green. Keep Render automatic deployment disabled. A staging release requires reviewed code, fresh green checks, explicit verification of the deployed commit, live TLS and least-privilege checks, real non-production identity-provider validation, retention execution, backup/restore evidence and the end-to-end synthetic-tenant journey. Production requires a separate readiness decision after staging acceptance.
