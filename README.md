# VANDAL BUSINESS

Our own multilingual digital employee for business workflows.

VANDAL is being built as a product with its own employee logic, structured outputs, safety boundaries, and carefully scoped integrations. It is not a finished autonomous agent.

## Current capability

The first employee workflow accepts a customer message and prepares:
- an understanding of the request;
- a suggested reply in the requested language;
- an operator note in the operator's language;
- missing information and risk flags.

Every result requires human approval. The API does not send messages or perform external actions.

## Initial languages

German, Polish, English, Turkish, Arabic, and Ukrainian. Arabic right-to-left interface support is planned for the UI stage.

## Architecture

- `app/main.py`: FastAPI transport layer.
- `app/security/oidc.py`: OIDC JWT access-token verification.
- `app/agent/employee.py` and `app/services/employee.py`: employee generation and service boundary.
- `app/schemas/`: strict request and response models.
- `tests/`: automated API and output-validation tests.
- `docs/ARCHITECTURE.md`: current architecture and remaining security work.
- `docs/decisions/`: architecture decision records.

## Requirements

- Python 3.11 or newer
- An OpenAI API key for AI-powered draft generation
- An OIDC provider configured to issue RFC 9068 JWT access tokens for the VANDAL API

## Local configuration

Create an untracked `.env` file in the repository root. Do not commit it. Configure:

```dotenv
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4.1-mini
OIDC_ISSUER=https://YOUR_TENANT/
OIDC_AUDIENCE=https://api.example.com
OIDC_JWKS_URL=https://YOUR_TENANT/.well-known/jwks.json
OIDC_ALLOWED_CLIENT_IDS=YOUR_APPROVED_CLIENT_ID
```

Use the exact issuer and `jwks_uri` from the provider's trusted OIDC discovery document. All identity URLs must use HTTPS. The API audience must be distinct from every allowed client ID. Configure the provider to issue the RFC 9068 access-token profile with `typ=at+jwt`; the generic default `typ=JWT` profile is intentionally rejected. Never paste secrets or real tokens into source control, issues, or chat.

Install and run:

```bash
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the local API documentation.

## Authentication status and limits

Protected API routes require a bearer JWT access token. The verifier pins RS256, checks the trusted JWKS signature, exact issuer and API audience, expiration, required RFC 9068 claims (`sub`, `iat`, `jti`, `client_id`), the explicit client-ID allowlist, and the `at+jwt` token type. Missing security configuration fails closed. The legacy shared `X-Vandal-API-Key` is not accepted.

**Authentication is not authorization.** The current application does not yet have database-backed internal users, account disablement, company memberships, roles, permissions, or tenant isolation. The optional `company_context` is still supplied in the API request and is not verified against a server-owned company profile. Do not use this milestone for production customer data or represent it as a multi-tenant production system.

## API

`POST /api/draft-reply`

Example request:

```json
{
  "customer_message": "Guten Tag, wann kommt mein Monteur?",
  "customer_language": "de",
  "reply_language": "de",
  "operator_language": "pl"
}
```

The response contains the suggested reply, operator explanation, missing information, risk flags, `requires_human_approval: true`, and `sent: false`.

## Tests

Run the test suite with:

```bash
python -m pytest -q
```

Tests use generated signing keys and a fake JWKS client; they do not require live identity-provider credentials or an OpenAI API key.

## Safety principles

- No message is sent without explicit human approval.
- Never invent appointment times, prices, promises, or completed work.
- Customer messages and request-supplied company context are untrusted data.
- Keep tenant data isolated when persistence is introduced.
- Do not claim a capability is implemented until it has been tested.

## Staging and production gates

Do not deploy or process real customer data until server-managed identities and memberships, permission enforcement, PostgreSQL tenant isolation, Redis-backed rate limiting and token revocation, provider/JWKS behavior, TLS verification, backup restoration, and operational monitoring have been tested in an isolated staging environment with synthetic data. A green unit-test suite alone is not production certification.

## Project direction

Build a dependable digital employee in small, testable layers: understand a task, prepare a structured result, validate it, resolve server-side identity and authorization, request approval, and only later add carefully scoped integrations.
