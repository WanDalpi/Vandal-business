# VANDAL BUSINESS

VANDAL is a multilingual digital employee for business workflows. It prepares structured customer-reply drafts for a human operator; it does not autonomously send messages or perform external actions.

## Current backend capability

- FastAPI API with strict request/response validation.
- OIDC JWT access-token verification using RS256, trusted JWKS, exact issuer/API audience, RFC 9068 token profile, and an approved OAuth client-ID allowlist.
- Database-backed internal identity keyed by the exact pair `(iss, sub)`.
- Active/disabled account checks and server-managed company memberships with owner/admin/employee roles.
- Company-scoped API access; company profile facts are loaded from the authorized database record, not from request payloads.
- Every generated draft remains subject to human approval; responses include `requires_human_approval: true` and `sent: false`.

## Technology

- Python 3.11+
- FastAPI / Pydantic
- PostgreSQL via SQLAlchemy 2.x and psycopg 3
- Alembic database migrations
- PyJWT with cryptographic signature verification
- OpenAI Responses API for draft generation

## Local development

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

The application requires a PostgreSQL database for authenticated routes. Set the following values in an untracked local `.env` file or environment variables:

```dotenv
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4.1-mini
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME
OIDC_ISSUER=https://YOUR_TENANT/
OIDC_AUDIENCE=https://api.example.com
OIDC_JWKS_URL=https://YOUR_TENANT/.well-known/jwks.json
OIDC_ALLOWED_CLIENT_IDS=YOUR_APPROVED_CLIENT_ID
```

Use a provider-supported TLS database connection. The database URL is a secret and must never be committed. The SQLAlchemy URL must use the `postgresql+psycopg://` driver. Authentication requires the identity provider to issue RFC 9068 JWT access tokens with `typ=at+jwt` (or `application/at+jwt`); generic `typ=JWT` tokens are intentionally rejected.

Run migrations before starting the API:

```bash
alembic upgrade head
```

Create the first company owner from a trusted admin environment, after the identity provider is configured and the database is migrated:

```bash
python -m app.admin.bootstrap_owner \
  --issuer "https://YOUR_TENANT/" \
  --subject "YOUR-EXACT-OIDC-SUBJECT" \
  --company-name "Your Company GmbH" \
  --industry "Your industry"
```

The bootstrap command requires interactive confirmation and only works while the users table is empty. The issuer and subject must be copied from the identity provider's trusted admin console. Do not identify users by email. See [database setup](app/db/README.md).

Start the API:

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the local API documentation.

## API

### `POST /api/draft-reply`

Request:

```json
{
  "customer_message": "Guten Tag, wann kommt mein Monteur?",
  "customer_language": "de",
  "reply_language": "de",
  "operator_language": "pl",
  "company_id": "OPTIONAL-UUID-WHEN-USER-HAS-MULTIPLE-COMPANIES"
}
```

When the user has exactly one active company membership, the server resolves it automatically. If there are multiple active memberships, `company_id` is required and must match an active server-side membership. The caller cannot provide company facts, tenant roles, or permissions. VANDAL loads the company's context from PostgreSQL after authorization.

### Company endpoints

- `GET /api/companies/{company_id}`: read the authorized company profile.
- `GET /api/companies/{company_id}/members`: owner/admin only; returns the active member IDs and roles, not email addresses or profile data.

## Authorization rules

- An external identity maps to an internal user by exact `(iss, sub)`; email is mutable metadata only.
- Users must be provisioned by an administrator. There is no public self-registration.
- Disabled users are denied even if their OIDC token is still valid.
- Active company membership is required for every company-scoped route.
- Owner/admin can read the company member roster; employees cannot.
- A caller-supplied foreign company ID returns 404, without disclosing whether that company exists.
- Role claims and tenant identifiers in JWTs or request bodies are not authorization sources.
- Missing database or invalid database configuration fails closed.

## Tests

```bash
python -m compileall -q app alembic
python -m pytest -q
```

Automated tests use an isolated in-memory SQLite database and generated RSA keys. They exercise application authorization logic, but they do not prove a live PostgreSQL migration, production database TLS, or a real identity-provider configuration.

## Remaining security work

This is an authorization foundation, not a production-ready multi-tenant service. Still required before Staging:
- Validate Alembic migrations against an actual disposable PostgreSQL instance.
- Add PostgreSQL Row-Level Security after transaction-scoped tenant context is implemented.
- Add audited administrative workflows for disabling users, changing memberships/roles, and inviting employees.
- Add rate limiting, audit events, secret rotation, retention/deletion policy, backup/restore drills, and operational monitoring.
- Verify Auth0 RFC 9068 configuration and all staging controls using synthetic accounts/data.

No Staging or Production deployment is performed by this repository change. No hosted database is provisioned automatically.


## Post-quantum cryptography readiness

A repository-level assessment and staged PQC migration plan is maintained in [docs/POST_QUANTUM_READINESS.md](docs/POST_QUANTUM_READINESS.md). VANDAL is **not** currently post-quantum secure. The assessment does not enable experimental algorithms or change the existing pinned RS256 OIDC verifier. Deployment TLS and provider capabilities still require independent verification.


## Transport security

Deployment TLS requirements for PostgreSQL and Redis are documented in [Transport Security](docs/TRANSPORT_SECURITY.md). Staging and production require PostgreSQL `sslmode=verify-full` and Redis `rediss://`; local development remains configurable.
