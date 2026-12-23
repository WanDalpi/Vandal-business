# External security validation plan

Status: preparation only. This document defines evidence required before a production deployment. It does not claim that any live provider test has passed.

## Operating rules

- Use isolated, disposable staging resources. Never use production customer data.
- Keep credentials in the hosting provider's secret manager or GitHub Actions environment secrets; never commit them or paste them into issues, logs, or this document.
- Record provider, region, resource identifier (non-secret), test date, software versions, result, and sanitized evidence.
- Every negative test must fail safely. A skipped test is not a pass.
- Keep the four tracks independent. Each can be provisioned and tested separately; the only shared dependency is an isolated staging environment and a documented owner for its secrets.
- Tear down disposable resources after evidence is captured, unless retention is explicitly required.

## Track A — live OIDC and JWKS rotation

Provider direction: Auth0 is the initial provider choice in the authentication PR; a dedicated non-production tenant/API is required.

Prerequisites:
- Dedicated test tenant and API audience, separate from production.
- Exact issuer URL and audience recorded as non-secret configuration.
- Test client credentials stored only in a secret manager.
- Two independently generated signing keys and a controlled rotation procedure.

Test sequence:
1. Validate a correctly signed RS256 access token with the expected issuer, audience, expiry, and required claims.
2. Reject wrong issuer, wrong audience, expired token, future `nbf`, unsupported algorithm, missing `kid`, and invalid signature.
3. Publish a second JWKS key with a distinct `kid`; issue tokens with the new key and confirm successful validation while the old key remains published.
4. Remove the old key after the documented overlap period; confirm cached-key behavior is bounded by the configured JWKS cache lifetime and the old key is no longer accepted after expiry/refresh.
5. Present an unknown `kid`; confirm a bounded JWKS refresh occurs and unknown keys are rejected.
6. Simulate IdP/JWKS unavailability; confirm authentication fails closed and does not silently accept stale/unverified credentials.
7. Verify logout/revocation behavior for an already-issued access token against the live Redis-backed denylist.

Evidence required:
- Sanitized test output showing both key IDs and each expected accept/reject result.
- JWKS cache TTL and rotation overlap documented.
- No access tokens, client secrets, private keys, or full authorization headers in evidence.

## Track B — hosted Redis durability, eviction, and recovery

Provider: not selected. Do not assume a candidate provider satisfies these requirements until its actual plan/configuration is inspected.

Prerequisites:
- Dedicated staging Redis instance in the same intended region as the API.
- Provider documentation and actual instance settings for eviction policy, persistence, backups, failover, maintenance, and recovery point/objectives.
- TLS endpoint and CA chain available to the staging runtime.

Test sequence:
1. Confirm the effective eviction policy is `noeviction`; record the actual provider setting, not only an application-side expectation.
2. Confirm persistence mode and backup schedule/retention. Determine whether acknowledged writes can be lost during restart/failover.
3. Write uniquely identifiable test keys, force a controlled restart/failover using provider-supported controls, and verify expected key survival against the documented durability guarantee.
4. Exercise memory pressure in a disposable instance; confirm writes fail visibly rather than silently evicting revocation/rate-limit keys.
5. Test client reconnection, bounded timeouts, health reporting, and fail-closed behavior when Redis is unavailable.
6. Restore or recover data using the provider's documented procedure and verify the outcome.

Evidence required:
- Redacted configuration screenshots/export, provider docs, restart/failover timestamps, before/after key checks, and sanitized application logs.
- Explicitly document which Redis data is durable versus intentionally ephemeral (for example, rate-limit counters versus revocation records).

## Track C — real TLS certificate and hostname verification

Prerequisites:
- Staging API runtime, PostgreSQL endpoint, and Redis endpoint with DNS names and publicly or privately trusted CA chains as appropriate.
- Certificate SANs match the exact DNS hostnames used by clients.
- Runtime configuration uses PostgreSQL certificate/hostname verification (for example, `sslmode=verify-full`) and Redis TLS with certificate validation enabled.

Test sequence:
1. Connect to PostgreSQL using the intended hostname and trusted CA; confirm TLS is negotiated and hostname verification succeeds.
2. Connect to Redis over TLS using the intended hostname and trusted CA; confirm certificate validation succeeds.
3. Repeat each connection with an untrusted CA; connection must fail.
4. Repeat with a hostname that does not match the certificate SAN; connection must fail.
5. Confirm there is no fallback to plaintext and no insecure mode enabled after a TLS error.
6. Record negotiated TLS version and certificate chain metadata without exposing credentials.

Evidence required:
- Sanitized client connection output, server/provider TLS configuration, certificate issuer/subject/SAN/validity metadata, and negative-test failures.
- Do not store private keys or full connection strings containing passwords.

## Track D — PostgreSQL backup and restore

Prerequisites:
- Isolated staging PostgreSQL instance and a separate empty restore target.
- Defined backup format, schedule, encryption, retention, access controls, and recovery objectives.
- Dedicated least-privilege roles matching the application's migration/runtime separation.

Test sequence:
1. Create a known fixture dataset across representative tenant-scoped tables, including rows protected by RLS where applicable.
2. Take a backup using the documented production-intended procedure; record start/end time and artifact checksum.
3. Restore into a clean, isolated target using the documented recovery procedure.
4. Verify schema, constraints, indexes, extensions, migration version/Alembic head, row counts, and deterministic fixture checksums.
5. Verify tenant isolation and RLS behavior after restore using separate tenant identities/roles.
6. Run the application integration smoke tests against the restored target.
7. Record measured recovery time and the age of the restored data; compare with the agreed RTO/RPO.

Evidence required:
- Backup checksum and timestamps, restore logs, schema/migration checks, fixture verification, RLS tests, and measured RTO/RPO.
- A successful backup command alone is not a restore test.

## Gate and sign-off

A track is complete only when all required positive and negative tests pass and evidence is reviewed. Any provider limitation, data loss, hostname-validation bypass, unexpected token acceptance, or silent Redis eviction is a blocker. Do not weaken the `main-protection` ruleset to make a check green. Production readiness requires all four tracks plus the CodeQL gate to be green.
