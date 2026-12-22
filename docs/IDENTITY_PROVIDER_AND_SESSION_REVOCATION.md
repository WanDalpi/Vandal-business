# Identity provider and session revocation audit

**Assessment date:** 2026-12-22  
**Scope:** public vendor documentation and the repository branch `security/idp-session-revocation-audit`. No identity-provider tenant, application, credentials, or live token has been provisioned or tested.  
**Decision:** no provider is selected. Auth0 is a viable candidate for a controlled proof of compatibility, not an approved production choice.

## Executive findings

1. VANDAL's current OIDC verifier is aligned with the core RFC 9068 access-token profile shape: `typ=at+jwt`, asymmetric RS256, issuer, audience, expiry, subject, issued-at, token ID (`jti`), and `client_id`. It also applies a deployment-controlled client allowlist and rejects untrusted key references in JWT headers.
2. Auth0 documents RFC 9068 as generally available and selectable per API. It is not the default profile: the API must explicitly opt in. Auth0's published comparison says the RFC 9068 profile supplies `jti` and `client_id`, unlike its legacy profile's `azp` convention.
3. A self-contained JWT access token is not immediately invalidated by an IdP logout or refresh-token revocation. Auth0 explicitly documents that JWT access tokens remain valid until expiry. Therefore IdP logout/revocation alone cannot provide immediate API-side session termination for VANDAL's local JWT verification model.
4. Auth0's December 16, 2026 PQC roadmap targets general availability of ML-DSA token signing in Q2 2027, with verifier/SDK updates targeted for H1 2027. These are roadmap targets, not a feature currently verified in a VANDAL tenant. The same roadmap describes hybrid X25519MLKEM768 transport support for supported Auth0 cloud connections; this does not make JWT signatures post-quantum.
5. The OpenID Foundation's October 2026 library snapshot lists PyJWT as having no ML-DSA adoption plan at that time. The current VANDAL verifier uses PyJWT. An IdP signing milestone alone is therefore insufficient: Python verification, JWKS representation, JOSE algorithm registration, proxies/header limits, and end-to-end client compatibility must all be ready.
6. VANDAL already has account-wide local invalidation: disabling/re-enabling an account advances `users.token_valid_after`, and the API rejects tokens issued at or before that cutoff. The operator CLI explicitly tells operators to separately revoke IdP sessions and refresh tokens. There is no per-token or per-device session revocation registry in the inspected code.

## Provider evidence

### Auth0 — candidate for proof of compatibility

| Requirement | Evidence | Assessment |
|---|---|---|
| RFC 9068 access-token profile | Auth0 says RFC 9068 is GA and selectable per API. | Documented support; must explicitly configure and test. |
| Required claims | Auth0 says the RFC profile includes `jti` and `client_id`. | Matches VANDAL's current required claims; still verify a real issued token. |
| Refresh-token security | Auth0 documents refresh-token rotation and reuse detection. | Suitable control when enabled and tested. |
| Refresh-token revocation | Auth0 documents `/oauth/revoke` and Management API revocation paths. | Can revoke refresh-token grants; does not make already-issued JWT access tokens immediately invalid. |
| Logout/session | Auth0 documents multiple session layers and confirms JWT access tokens remain valid until expiry. | Must pair IdP logout with VANDAL-side invalidation. |
| ML-DSA | Okta/Auth0's Dec 16, 2026 roadmap targets Auth0 ML-DSA token-signing GA in Q2 2027. | Roadmap only as of assessment date; not currently accepted by this application. |
| Hybrid TLS | The roadmap describes supported Auth0 cloud connections using hybrid X25519MLKEM768, with broader milestones in 2027. | Must verify the actual tenant hostname, client path, TLS negotiation, and date of availability. |

### Okta — alternative to keep under review

- Okta documents refresh-token rotation and reuse detection. On detected reuse, it invalidates the latest refresh token and access tokens issued since authentication.
- Okta's logout endpoint terminates the Okta browser session but does not, by itself, revoke already-issued access and refresh tokens; separate revocation is required.
- Okta's December 2026 PQC roadmap targets ML-DSA token-signing GA in H2 2027 and verifier/SDK updates in H2 2027.
- Public evidence gathered for this audit did not establish that the specific Okta authorization-server configuration VANDAL would use can issue the exact RFC 9068 profile required by the current verifier. Treat that as **unverified**, not unsupported.

## Current VANDAL revocation controls

### Present

- `users.status=disabled` blocks the account at the API authorization layer.
- `users.token_valid_after` is advanced during account disable/enable operations.
- The API rejects tokens where `iat <= token_valid_after`.
- The operator lifecycle operation and its audit event are committed together.
- The operator CLI reminds the operator to revoke external IdP sessions and refresh tokens separately.

### Missing

- A VANDAL-owned per-token revocation check keyed by trusted `iss` and `jti`.
- A stable session identifier contract for selective per-device/session revocation. RFC 9068 does not itself guarantee a provider-specific `sid` claim.
- A tested automated administrative integration for ending IdP sessions and revoking refresh-token grants.
- A tested logout workflow that covers browser/app session, IdP session, refresh token, and already-issued access token.
- A measured upper bound for how long a copied access token remains usable after logout.

## Recommended revocation design

Do not rely on provider logout as the sole kill switch. Preserve the current account-wide cutoff and add a VANDAL-controlled revocation layer before any production rollout.

1. **Short-lived access tokens:** configure a short, documented access-token lifetime (initial target 5–10 minutes, subject to provider capabilities and user experience). Never use a long-lived JWT as a session.
2. **Per-token revocation:** on every authenticated API request, check a shared revocation store for the tuple `(iss, jti)`. Store revoked entries until the token's `exp` plus clock-skew allowance, then expire them. Do not store raw bearer tokens.
3. **Per-session revocation:** only enable selective device/session logout if the provider emits a stable, documented session identifier in access tokens and guarantees its semantics. Otherwise provide account-wide invalidation using `token_valid_after`; do not invent a `sid` claim.
4. **Shared, fail-closed storage:** use a shared store across all API workers. If the revocation check cannot be completed, protected routes must fail closed rather than silently accepting a token. Do not use process-local memory as the source of truth.
5. **IdP actions:** separately end the IdP browser session and revoke the refresh-token grant using the provider's supported administrative/API workflow. Keep provider credentials in a dedicated secret store with least privilege; never put them in the browser or repository.
6. **Audit:** record actor, target internal user, issuer, token/session identifier hash, action, timestamp, and result. Never log access tokens, refresh tokens, authorization headers, or secrets.
7. **Race and failure tests:** verify logout/revocation under concurrent requests, Redis/store outage, provider outage, clock skew, refresh-token reuse, key rotation, and account re-enablement.

A Redis-backed `jti` denylist is a practical first implementation because VANDAL already plans to use shared Redis for distributed rate limiting. It must remain a separate security control with its own key namespace, TTL rules, availability tests, and fail-closed behavior. Rate-limit counters are not a revocation list.

## Implemented VANDAL-side token revocation (this branch)

The engineering follow-up now adds a shared Redis-backed access-token denylist:

- `app/security/token_revocation.py` derives a namespaced Redis key from SHA-256 digests of the verified issuer and `jti`. The raw bearer token and token digest are never used as the key.
- Each authenticated request checks the revocation store after signature and claim validation. A revoked token returns HTTP 401.
- A Redis lookup failure returns HTTP 503; there is no local-memory fallback and protected requests do not proceed.
- `POST /api/auth/logout` revokes the exact verified access token presented by the caller. A subsequent replay of that same token is rejected.
- Revocation entries expire at JWT `exp` plus the configured 30-second clock-skew allowance.
- The implementation reuses the existing shared Redis client and its transport validation. Rate-limit counters and revocation keys use separate namespaces. This does not isolate their memory-eviction or durability failure domain: Staging/Production must use Redis with a no-eviction policy, suitable persistence/HA, capacity alerts, and a tested recovery procedure. A separate logical Redis database alone is not sufficient to prevent memory eviction.
- Automated tests cover logout/replay rejection, read/write Redis failures, and hashed issuer/JTI key construction.
- The CI workflow now starts a disposable Redis 7 service alongside PostgreSQL 16. Live Redis integration tests verify revocation write/read and TTL, issuer isolation, 64 concurrent revoke writers with 128 concurrent readers, a 64-reader/8-writer logout race followed by consistent final-state checks, and the OIDC dependency's HTTP 401 behavior for a revoked signed token.
- A separate OIDC dependency test injects a Redis connection loss and verifies HTTP 503 with `Retry-After: 5`; no local fallback is permitted.
- GitHub Actions now runs PostgreSQL 16 and Redis 7 together. The current workflow also uses a separate non-superuser migration role, a separate privileged fixture role, and a restricted application/operator role; the migration step is tested with `DATABASE_URL` deliberately empty.
- The Redis integration tests must not be reported as passed if they were skipped for a missing `REDIS_URL`. The latest successful integrated run is recorded in the PR validation section and includes the live Redis round-trip, TTL, concurrency, logout/replay, and fail-closed checks.
- This remains disposable-CI evidence, not a live hosted Redis, IdP, or production certification.

This is per-token logout, not a full browser-session or per-device session manager. It does not revoke the IdP browser cookie or refresh-token grant. Those remain separate provider operations. Account-wide `token_valid_after` remains in place as an independent control.

## Required proof-of-compatibility tests before selecting a provider

- Obtain discovery metadata and JWKS from a dedicated sandbox tenant.
- Configure a custom API/resource audience and explicitly enable RFC 9068.
- Capture real access tokens from Authorization Code + PKCE and verify the exact header/claims against VANDAL's strict verifier.
- Confirm the token's `iss`, `aud`, `typ`, `alg`, `kid`, `jti`, `client_id`, `sub`, `iat`, and `exp`; confirm API audience is distinct from client ID.
- Verify JWKS key rotation, unknown `kid`, stale cache behavior, and issuer/JWKS outage behavior.
- Verify refresh-token rotation, reuse detection, grant revocation, browser logout, and the actual lifetime of a previously issued access token.
- Verify whether a stable session claim is available and documented before promising per-device logout.
- For ML-DSA, wait for documented GA and test provider-issued JWKS and tokens using a maintained Python JOSE/JWT verifier. Test large token/header handling through every proxy. Keep RS256 pinned until all of these pass; never accept an algorithm merely because it appears in an untrusted JWT header.
- Verify hybrid TLS on the actual VANDAL-to-IdP network path using negotiated TLS evidence; a vendor roadmap or HTTPS URL is not proof.

## Decision gates

- **Now:** no tenant provisioning or provider selection. Preserve RS256 and the strict verifier.
- **Implemented locally:** per-access-token revocation and API logout semantics use shared Redis and fail closed on lookup/write failures. This is not a full IdP/browser/refresh-token logout.
- **Staging gate:** verify Redis no-eviction/durability/HA and recovery, then test actual hosted Redis TLS and concurrent logout behavior. Verify the provider's token lifetime and the full login/logout/refresh flow with synthetic accounts.
- **Provider proof:** Auth0 may be used for a sandbox-only RFC 9068 interoperability test after an explicit provider selection. Okta remains an alternative pending RFC 9068 evidence for the intended authorization-server product.
- **PQC migration:** revisit after the provider's ML-DSA feature reaches GA and the Python verifier/JWKS ecosystem supports the exact interoperable profile. Do not claim VANDAL is quantum-safe before end-to-end evidence exists.

## Sources reviewed

- RFC 9068: https://www.rfc-editor.org/rfc/rfc9068.html
- Auth0 RFC 9068 GA announcement: https://auth0.com/blog/jwt-access-tokens-profiles-now-in-ga/
- Auth0 invalidating access tokens after logout: https://support.auth0.com/center/s/article/Invalidate-the-API-token-after-user-logout
- Auth0 refresh tokens and rotation: https://auth0.com/docs/secure/tokens/refresh-tokens
- Auth0 refresh-token revocation: https://github.com/auth0/docs/blob/master/articles/tokens/guides/revoke-refresh-tokens.md
- Okta refresh-token rotation: https://developer.okta.com/docs/guides/refresh-tokens/
- Okta logout and revocation distinction: https://support.okta.com/help/s/article/using-the-logout-endpoint-and-revoking-user-tokens?language=en_US
- Okta/Auth0 PQC roadmap, Dec 16, 2026: https://www.okta.com/blog/identity-security/post-quantum-cryptography-readiness/
- OpenID Foundation ML-DSA JWT library snapshot, Oct 2026: https://openid.net/post-quantum-openid-connect/

**Security statement:** this is a repository and public-documentation audit. It is not a live provider certification, tenant configuration review, or production readiness approval.
