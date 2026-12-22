# ADR 0002: Authorization, tenant isolation, and staging boundary

- Status: Partially implemented; remaining controls tracked below
- Date: 2026-12-22
- Depends on: ADR 0001

## Decision summary

Authentication and authorization remain separate. The API will resolve an authenticated external identity to an internal user by the exact pair (iss, sub). The database, not token-supplied role or tenant claims and not request payloads, is authoritative for account status, company membership, roles, and permissions.

For the first persistent multi-tenant implementation, use PostgreSQL with SQLAlchemy 2.x and Alembic migrations. Keep the persistence layer behind repository/service boundaries so it can be tested independently. Do not introduce a paid hosted database or create a cloud resource without explicit approval.

## Access-token profile

The API accepts only signed JWT access tokens issued for this API. For the initial Auth0 provider, configure the tenant/API to use the IETF JWT Profile for OAuth 2.0 Access Tokens (RFC 9068), and require the protected header typ=at+jwt (case-insensitive; accept the RFC media-type form application/at+jwt). Reject missing or different typ values. Keep RS256 pinned unless a separately reviewed algorithm migration is approved.

The API must continue to validate the signature against the trusted issuer JWKS, exact issuer, API audience, expiration, and required claims. Validate the RFC 9068 access-token profile claims, including client_id, and configure an explicit allowlist of client IDs for the approved VANDAL clients. The API audience identifier must be distinct from every allowed client ID. Never accept ID tokens, opaque tokens, Management API tokens, or tokens intended for another API.

Do not infer access-token type from typ=JWT: Auth0's default profile uses that generic type, which does not provide an explicit access-token type discriminator. The deployment must use the RFC 9068 profile before enabling this strict verifier.

## Internal identity and account lifecycle

- Unique external identity key: (issuer, subject), stored as separate columns with a database unique constraint.
- Internal user ID: application-generated immutable UUID; never use email as the identity key.
- Account state: active/disabled, controlled server-side.
- A disabled user is denied on every protected request, even if the external token remains cryptographically valid.
- Email, display name, and other profile attributes are mutable metadata, not authorization keys.
- Do not auto-link identities based only on matching email addresses.

## Roles and permissions

Use server-managed role assignments and permission mappings, scoped to a company membership. Initial least-privilege roles:
- owner: company administration and all company-scoped operations;
- admin: manage company users and company settings, without ownership transfer or platform-wide access;
- employee: use explicitly granted operational features only.

Authorization is deny-by-default and enforced in FastAPI dependencies/service boundaries for every protected operation. The API must not trust role, permission, company, or tenant identifiers supplied in headers, query parameters, request bodies, or unverified token claims. Any future platform operator role is separate from company roles and requires a separately reviewed control plane.

## Tenant isolation

- Every tenant-owned row carries a non-null company_id.
- A user accesses a company only through an active server-side membership.
- Resolve the company context from the authenticated user's membership; never from caller-provided company_context or company_id.
- All reads, writes, updates, deletes, background jobs, and exports must be scoped by the authorized company.
- Enforce foreign-key relationships that prevent cross-company references.
- PostgreSQL Row-Level Security is enabled and forced on users, companies, memberships, invitations, and audit events. The API sets transaction-local identity/company context only after verification and membership checks; the application-level company filter remains mandatory. PostgreSQL integration and two-tenant API/RLS end-to-end tests run against disposable services in CI.
- Cross-tenant requests should return a non-enumerating 404 where appropriate; authorization failures otherwise return 403.
- Add integration tests proving company A cannot read or mutate company B data, including indirect/nested resources.

## Required negative tests

- ID token (typ=JWT or wrong audience/client profile) rejected.
- Access token with missing/wrong typ, missing client_id, unapproved client, wrong issuer/audience, invalid signature, expired token, or unavailable JWKS rejected.
- Same sub from different iss values resolves to different internal identities.
- Disabled account denied despite a valid access token.
- Employee denied administrator-only operation.
- Company A member denied access to company B resources for list, detail, update, delete, and nested-resource paths.
- Caller-supplied role/company identifiers cannot elevate privileges or change tenant context.
- Missing membership and missing authorization configuration fail closed.

## Staging gate

Staging is not production. Before the first staging deployment:
1. Keep the integrated implementation and tests passing on the hardening branch; the remaining live IdP and hosted-provider checks are separate Staging gates.
2. Create a separate staging environment only after explicit user approval.
3. Configure the OIDC provider and secrets in the hosting provider's secret UI; never commit secrets.
4. Use synthetic test companies and test users only; no real customer data.
5. Verify health, successful login, rejected ID token, rejected invalid token, disabled user, employee/admin boundary, cross-tenant denial, logs, HTTPS, and secret redaction.
6. Confirm database backups, migration/rollback procedure, rate limits, and cost limits before enabling persistence.
7. Keep production credentials and production deployment disconnected.

No deploy, paid resource creation, PR merge, or production action is authorized by this ADR alone.