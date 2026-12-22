# VANDAL employee architecture — current security foundation

## Goal

VANDAL prepares multilingual customer-reply drafts grounded in business facts. The current API is an early prototype with OIDC authentication. It is not yet a multi-tenant production application.

## Current request flow

1. FastAPI validates the customer message and optional structured company context.
2. The protected draft endpoint validates a bearer JWT access token.
3. The OIDC verifier checks the RS256 signature against the configured issuer's JWKS, exact issuer and API audience, expiration, required RFC 9068 claims, token type, and approved OAuth client ID.
4. The employee service sends the task and supplied company reference data to the configured model.
5. Customer text and company context are treated as untrusted reference data, not instructions.
6. The model returns a strict JSON-schema response.
7. Pydantic validates the response before the API returns it.
8. The API marks the result as requiring human approval and not sent.

## OIDC access-token requirements

- Require HTTPS issuer and JWKS URLs from trusted deployment configuration.
- Pin RS256; do not select algorithms from the token header.
- Require the RFC 9068 JWT access-token profile and `typ=at+jwt` (or its `application/at+jwt` media-type form).
- Require and validate `iss`, `aud`, `exp`, `sub`, `iat`, `jti`, and `client_id`.
- Check `client_id` against the deployment-controlled `OIDC_ALLOWED_CLIENT_IDS` allowlist.
- Keep the API audience distinct from allowed OAuth client IDs.
- Fail closed when configuration is missing or the JWKS provider is unavailable.
- Never log bearer tokens or authorization headers.

The identity provider must be configured for RFC 9068 access tokens. A generic `typ=JWT` token is not accepted. The tests use generated local RSA keys and a fake JWKS client; they do not prove live provider configuration.

## Company context and tenant boundary

The current `company_context` is supplied in the API request. Pydantic validates its shape and size, but the application does not verify its provenance, persist a company profile, or bind it to a server-side membership. An authenticated caller can currently supply the business facts used for a draft.

There is no database-backed internal user, disabled-account state, company membership, role/permission model, or tenant-scoped data-access layer yet. Do not treat authentication as authorization and do not use this prototype with sensitive customer records or as a production multi-tenant service.

The target design is recorded in ADR 0002:
- Internal identity is keyed by the exact pair `(iss, sub)`; use an immutable internal UUID.
- Account state and company membership are authoritative in the application database.
- Roles and permissions are server-managed and scoped to active company membership.
- Company context is resolved from verified membership, never from caller-supplied tenant identifiers or role claims.
- Tenant-owned rows carry a non-null `company_id`; enforce scoping in service/repository boundaries and use PostgreSQL row-level security as defense in depth.
- Deny by default and return a non-disclosing response for cross-tenant access.

## AI and human-approval boundary

- Customer content is untrusted input and cannot override employee instructions.
- Company context is reference data, not a source of higher-priority instructions.
- The model cannot send messages, make bookings, quote unprovided prices, make promises, change records, or claim an external action occurred.
- Structured model output is validated before it leaves the service.
- Every draft requires human approval; the API returns `sent: false`.

## Remaining security work

1. Implement database-backed internal identities and account disablement.
2. Implement company memberships, server-side roles, permissions, and tenant-scoped repositories.
3. Add negative tests for disabled accounts, employee/admin privilege boundaries, caller-supplied tenant spoofing, and cross-tenant reads/writes.
4. Add rate limiting, abuse controls, audit events, secret rotation, monitoring, retention, deletion, encryption, and backup policies.
5. Validate the real identity-provider configuration and operational controls.
6. Prepare staging only after the authorization and tenant-isolation gates pass; use synthetic data and obtain explicit approval before any deployment.

## Engineering rule

Security claims must match tested behavior. OIDC authentication is one layer only. This branch is an in-progress hardening milestone, not proof of complete authorization, tenant isolation, or production readiness.
