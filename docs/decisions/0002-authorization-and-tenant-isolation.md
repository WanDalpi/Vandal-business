# ADR 0002: Authorization, tenant isolation, and staging boundary

- Status: Accepted; implementation exists in the stacked Draft security PR chain, not merged or deployed.
- Date: 2026-12-25
- Depends on: ADR 0001

## Decision summary

Authentication and authorization remain separate. The API resolves an authenticated external identity to an internal user by the exact pair `(iss, sub)`. PostgreSQL, not token-supplied role/tenant claims or request payloads, is authoritative for account status, company membership, roles, and permissions.

Use PostgreSQL with SQLAlchemy 2.x and Alembic. Keep the runtime application role separate from the migration, bootstrap, and operator roles. Do not create hosted resources or deploy without explicit approval.

## OIDC access-token profile

- Accept signed JWT access tokens for the configured API audience only.
- Pin RS256; require the RFC 9068 access-token `typ` and a bounded non-empty `kid`.
- Reject unsupported algorithms, missing/invalid subject, oversized bearer tokens, unsupported critical headers, and untrusted key references/material (`jku`, `jwk`, `x5u`) before JWKS lookup.
- Verify signature against the trusted issuer JWKS, exact issuer, API audience, expiration, required RFC 9068 claims, and a deployment-controlled `client_id` allowlist.
- Never accept ID tokens, opaque tokens, Management API tokens, or tokens intended for another API.
- No PQC signing algorithm is enabled. RS256 remains the classical baseline pending provider and verifier interoperability evidence.

## Identity and account lifecycle

- Unique external identity key: immutable `(issuer, subject)`; internal user ID is an application-generated UUID.
- Email and display name are metadata, not identity or authorization keys. Do not auto-link identities by email.
- Disabled accounts are denied on every protected request.
- A trusted out-of-band operator CLI changes account status. PostgreSQL validates the exact operator role and reason context, advances `token_valid_after`, and writes an append-only audit event atomically.
- Access tokens with `iat <= token_valid_after` are rejected, including after re-enablement.
- A separate per-token denylist hashes issuer and `jti`, expires entries at token expiry plus clock-skew allowance, and fails closed if Redis is unavailable.
- `POST /api/auth/logout` revokes the presented access token only. It does not terminate the IdP browser session or revoke refresh-token grants; those remain provider-side operations.

## Tenant isolation and database roles

- Company access requires an active server-side membership and a server-managed role.
- PostgreSQL RLS is enabled and forced on tenant tables and the global user identity directory. Transaction-local context is set only after identity and membership authorization.
- The runtime application role is a non-superuser, non-owner, `NOBYPASSRLS` role with explicit table/column grants only.
- The migration role is separate and DDL-capable, but non-superuser and `NOBYPASSRLS`.
- The one-time bootstrap role is a restricted `BYPASSRLS` role with only the required first-owner SELECT/INSERT privileges. The CLI verifies role attributes and serializes bootstrap attempts with a transaction-scoped advisory lock.
- The operator role is a restricted `BYPASSRLS` role with column-limited access. It has SELECT-only access to the operator audit table; a fixed-search-path `SECURITY DEFINER` trigger is the sole writer.
- All production database URLs, including migration/bootstrap/operator URLs, require `sslmode=verify-full`. Production Redis requires `rediss://` with certificate and hostname verification.

## Shared Redis security state

Rate limiting and per-token revocation share a bounded Redis client and separate key namespaces. Staging/Production must use no-eviction, suitable persistence/HA, capacity alerts, and tested recovery. Redis loss or revocation-store unavailability must fail closed for protected requests. A separate logical Redis database does not isolate memory eviction or durability failure.

## Required negative and integration tests

- Reject invalid JWT headers, untrusted key references, wrong algorithm, malformed subject, oversized token, invalid issuer/audience/client, bad signature, expired token, unknown key, and JWKS outage.
- Deny disabled users and revoked tokens; return 503 when revocation storage is unavailable.
- Prove company A cannot read or mutate company B data, including nested resources and invitations.
- Prove application, migration, bootstrap, and operator roles have only their intended privileges.
- Prove operator audit cannot be forged or mutated and account changes require the reason context.
- Exercise Redis concurrency, TTL repair, token revocation, logout/replay denial, and fail-closed behavior.
- Exercise migration upgrade/downgrade/upgrade on PostgreSQL 16.

## Staging gate

Before any Staging deployment:
1. Obtain explicit approval to provision the environment and hosted resources.
2. Verify a real IdP sandbox's RFC 9068 profile, JWKS rotation, client allowlist, email verification, refresh-token behavior, and session revocation.
3. Verify actual PostgreSQL and Redis TLS handshakes, CA trust, hostname validation, and provider-side Redis no-eviction/persistence/HA settings.
4. Run two-company end-to-end tests with synthetic accounts and the exact restricted runtime role.
5. Exercise Redis/PostgreSQL outages, concurrency, backup restoration, migration recovery, secret rotation, monitoring, retention/deletion, and operational runbooks.
6. Keep production credentials and production deployment disconnected until separately approved.

A green repository CI run is not production certification. This ADR authorizes no merge, deployment, paid resource creation, or production action.
