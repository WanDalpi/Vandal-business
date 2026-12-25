# VANDAL employee architecture — authentication foundation

## Goal

VANDAL prepares multilingual customer-reply drafts grounded in company facts. Generated drafts require human approval; the API does not send customer communications.

## Current request flow

1. FastAPI validates the customer message and optional structured company context.
2. Protected API routes require an OAuth 2.0 Bearer access token.
3. The OIDC verifier checks the configured issuer, API audience, trusted JWKS signature, token lifetime, and required claims.
4. The employee service sends the task and company reference data to the configured model.
5. Company context is treated only as business reference data, not as instructions.
6. Customer text is explicitly treated as untrusted input.
7. The model returns a strict JSON-schema response.
8. Pydantic validates the response before the API returns it.
9. The API marks the result as requiring human approval and not sent.

## Company context fields

- Company name and industry.
- Short business description.
- Services offered.
- Service area and business hours.
- Business policies.
- Confirmed facts as key/value pairs.

The API validates shape and size, but does not yet persist profiles or prove that submitted facts are true. Company context must therefore come from a trusted operator integration before production use.

## OIDC authentication — first milestone

- Protected routes accept OAuth 2.0 Bearer access tokens, not the retired shared `X-Vandal-API-Key` prototype credential.
- The API validates JWT signatures using keys from the configured HTTPS OIDC JWKS endpoint.
- The verifier pins the configured signing algorithm and checks exact issuer and API audience.
- Required token claims and the configured client-ID allowlist are validated.
- Missing or insecure OIDC configuration fails closed. Invalid credentials are rejected; identity-provider/JWKS availability failures are not treated as successful authentication.
- Issuer, audience, JWKS URL, allowed client IDs, and other environment settings are deployment configuration. Client secrets and signing keys must remain in a secret manager and must never be committed.

This milestone establishes token authentication only. A valid identity-provider token does not by itself grant access to a company, role, or tenant. Server-managed users, memberships, permissions, PostgreSQL row-level security, token revocation, and distributed rate limiting are separate security milestones and must be validated before production customer data is used.

## API hardening

- Request models reject unexpected top-level fields.
- API responses include security headers such as `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
- API responses are marked `Cache-Control: no-store`.
- The API does not enable permissive CORS.
- Drafts still require human approval and are never sent.

## Remaining security and product work

1. Complete server-side user identity, company membership, role, and permission enforcement.
2. Enforce tenant isolation in PostgreSQL and test cross-tenant access denial.
3. Add token revocation and distributed rate limiting with fail-closed behavior.
4. Validate live identity-provider behavior, hosted Redis/PostgreSQL TLS, backup/restore, and operational monitoring.
5. Define data retention, deletion, encryption, and backup policies.
6. Complete security and deployment reviews before production use.

## Engineering rule

Security claims must match tested behavior. Authentication, company authorization, tenant isolation, and production infrastructure are separate guarantees; passing one does not imply the others. Company facts remain unverified input until a trusted workflow establishes their provenance.
