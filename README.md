# VANDAL BUSINESS

**A multilingual AI operations assistant for customer-facing teams.**

VANDAL helps a business turn incoming customer messages and company knowledge into structured reply drafts for a human operator. The product direction is a practical multilingual workspace for small and medium-sized businesses, starting with Berlin's diverse business market.

> **Product principle:** AI prepares; a person decides. VANDAL does not autonomously send customer messages or execute external actions.

## At a glance

| | |
|---|---|
| Product | Multilingual AI-assisted customer communication and business knowledge workflows |
| Initial market focus | Berlin-based and DACH small and medium-sized businesses |
| Primary users | Owners, administrators and customer-facing employees |
| Current technical foundation | Python, FastAPI, PostgreSQL, SQLAlchemy, OIDC |
| AI workflow | Structured drafts with human review |
| Project stage | Early product development; production readiness not yet established |

## The problem

Small businesses handle customer communication across languages, channels and staff members. Important service details are often scattered across messages, documents and individual employees' knowledge. This creates repetitive work, inconsistent answers and avoidable misunderstandings.

VANDAL is being built to give teams a shared, permission-aware workflow: use company-approved information to prepare clear customer replies, while keeping people in control of decisions and sending.

## Product direction

- **Multilingual communication:** support customer, reply and operator languages in one workflow.
- **Company-specific context:** ground drafts in a business's verified profile and approved knowledge.
- **Team workflows:** separate owner, administrator and employee permissions.
- **Conversation continuity:** retain relevant context with explicit retention and deletion controls.
- **Human approval:** keep generated content reviewable; no autonomous sending.
- **Responsible knowledge management:** preserve sources, review status and document history as these capabilities are completed and validated.

The language roadmap is intended to serve German, Turkish, Arabic, Polish, English, Ukrainian and other languages relevant to the local market. This is a product direction, not a claim that every language workflow is production-ready today.

## Current implementation baseline

The default branch currently documents and provides the following backend foundation:

- FastAPI API with strict request/response validation.
- OIDC access-token verification with RS256, trusted JWKS, issuer and API-audience checks, RFC 9068 access-token profile and approved client-ID allowlist.
- Internal identity mapping by the exact `(iss, sub)` pair.
- Active-account and server-managed company-membership checks.
- Company-scoped access and role-aware authorization.
- Structured AI-generated reply drafts that require human approval and are not sent by the application.

Additional product and security capabilities are being developed in separate, stacked pull requests. A feature described in an open pull request is **not** considered part of the default-branch release until it has been reviewed, merged and validated. See [development status](docs/DEVELOPMENT_STATUS.md).

## Technology

- Python 3.11+
- FastAPI and Pydantic
- PostgreSQL, SQLAlchemy 2.x and psycopg 3
- Alembic migrations
- PyJWT and cryptographic signature verification
- OpenAI Responses API for draft generation

## Repository guide

| Document | What it covers |
|---|---|
| [Investor overview](docs/INVESTOR_OVERVIEW.md) | Product thesis, target market, differentiation and current stage |
| [Development status](docs/DEVELOPMENT_STATUS.md) | What is on the default branch versus under development |
| [Architecture and security](docs/ARCHITECTURE_AND_SECURITY.md) | System boundaries, trust model and validation requirements |
| [Roadmap](docs/PRODUCT_ROADMAP.md) | Staged product and engineering priorities |
| [Database setup](app/db/README.md) | Database roles, migrations and setup guidance |

## Local development

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Set the required values in an untracked local `.env` file or environment variables:

```dotenv
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4.1-mini
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME
OIDC_ISSUER=https://YOUR_TENANT/
OIDC_AUDIENCE=https://api.example.com
OIDC_JWKS_URL=https://YOUR_TENANT/.well-known/jwks.json
OIDC_ALLOWED_CLIENT_IDS=YOUR_APPROVED_CLIENT_ID
```

Use a provider-supported TLS database connection. Never commit credentials, tokens, private keys or production connection strings. The SQLAlchemy URL must use the `postgresql+psycopg://` driver. Authentication requires RFC 9068 JWT access tokens with `typ=at+jwt` (or `application/at+jwt`); generic `typ=JWT` tokens are intentionally rejected.

Run migrations before starting the API:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for local API documentation.

### Bootstrap the first company owner

Only from a trusted administrator environment, after the identity provider is configured and the database is migrated:

```bash
python -m app.admin.bootstrap_owner \
  --issuer "https://YOUR_TENANT/" \
  --subject "YOUR-EXACT-OIDC-SUBJECT" \
  --company-name "Your Company GmbH" \
  --industry "Your industry"
```

The command requires interactive confirmation and only works while the users table is empty. Use the exact issuer and subject from the identity provider's trusted admin console; do not identify users by email.

## API overview

### `POST /api/draft-reply`

Accepts a customer message and language preferences, then returns a structured draft for operator review. Company context and permissions are resolved server-side. The caller cannot supply trusted company facts, tenant roles or permissions.

### Company endpoints

- `GET /api/companies/{company_id}`: read the authorized company profile.
- `GET /api/companies/{company_id}/members`: owner/admin access to the active member roster.

## Authorization principles

- External identity is mapped by exact `(iss, sub)`; email is mutable metadata, not an identity key.
- Users are provisioned by an administrator; there is no public self-registration.
- Disabled users are denied even if an access token has not expired.
- Active company membership is required for company-scoped access.
- A foreign company identifier returns 404 to avoid disclosing another tenant's existence.
- JWT role claims and caller-supplied tenant identifiers are not authorization sources.
- Missing or invalid database configuration fails closed.

## Tests and validation

```bash
python -m compileall -q app alembic
python -m pytest -q
```

Automated tests provide useful regression coverage, but a passing unit-test suite alone does not prove production readiness. PostgreSQL integration, real identity-provider validation, deployment controls, backup/restore and operational exercises must be assessed separately. See [development status](docs/DEVELOPMENT_STATUS.md).

## Stage and limitations

VANDAL is an early-stage software project. The repository is an engineering work-in-progress, not evidence of commercial traction, paying customers, audited security certification or production service-level commitments. No revenue, customer count, market share or investment return is claimed here.

The immediate objective is to complete a reliable, isolated staging validation path before any production launch. Production deployment is not implied by this documentation.

## Contact and collaboration

For technical review, product discussion or collaboration, open a GitHub issue or pull request in this repository. Do not post secrets, personal customer data or confidential business documents in public issues.
