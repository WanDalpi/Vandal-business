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


## Provider research shortlist — 2026-12-23

This is a documentation-based shortlist, not a provider selection or a live validation.
The actual service plan, EU region, configured policy, and recovery behavior must be
checked on the disposable staging instance before approval.

| Candidate | Eviction / memory pressure | Persistence and recovery | TLS | Main caveat |
|---|---|---|---|---|
| **Upstash Redis** | Eviction is disabled by default; writes are rejected at the storage limit. Enabling eviction can remove keys from durable storage too. | Durable Storage is always enabled and writes are stored in memory and block storage. Paid plans add replication; daily backup retention is documented as 1 or 3 days. | TLS is always enabled. | Vendor describes its own storage/eviction model rather than exposing the same full Redis server configuration surface. Verify TCP client behavior, backup export/restore, RPO, and the chosen EU region. Disable Auto Upgrade unless spend limits are explicitly approved. |
| **Aiven for Valkey** | No-eviction is the default; writes fail at maxmemory. | RDB persistence is on by default and snapshots are taken every 10 minutes by default; automatic backups run every 24 hours, with retention depending on plan. Recovery from a backup is possible; validate actual recovery time and RPO. | SSL is enabled by default. | Valkey is Redis-compatible, not Redis OSS itself. Verify library/command compatibility and exact backup retention/PITR entitlement on the selected plan. |
| **Redis Cloud** | A selectable `no eviction` policy is available. | Paid Essentials supports AOF every second and snapshots; Pro supports AOF every write plus configurable snapshots. Remote backups: paid Essentials every 24 hours; Pro can be more frequent. | TLS is available on paid plans but is not enabled by default. | Free Essentials has no persistence and no TLS. Configure both explicitly; do not select a free tier for revocation/session state. |
| **AWS ElastiCache for Valkey / Redis OSS** | Configure a custom parameter group with `maxmemory-policy=noeviction`; the default may be `volatile-lru`. | Durable Valkey clusters offer synchronous writes (acknowledged writes durable before reply) or asynchronous writes (up to 10 seconds may be lost). Snapshots can be stored in S3 and restored to a new cache. | TLS is supported; enable it explicitly for node-based replication groups. Serverless has in-transit encryption enabled. | Strongest control surface, but more operational complexity and likely a heavier fit for the first small staging deployment. Confirm region, pricing, IAM/networking and exact durable-cluster eligibility. |

### Preliminary evaluation order

1. **Upstash** — simplest first disposable experiment: always-on TLS, durable-storage design,
   and write rejection instead of eviction by default. Do not equate its storage semantics
   with a native Redis `maxmemory-policy`; prove behavior with the application client and
   the actual plan.
2. **Aiven for Valkey** — strong alternative when explicit server-side no-eviction,
   visible RDB persistence, SSL defaults, and managed EU-region deployment are priorities.
3. **Redis Cloud paid plan** — attractive if AOF durability and Redis-native controls are
   important; reject Free Essentials for this workload.
4. **AWS ElastiCache durable Valkey** — technically strongest control/durability options,
   but defer until the product's scale and AWS operational requirements justify it.

### Mandatory checks before selecting any provider

- Verify an EU region close to the application (prefer Frankfurt if available on the
  chosen plan) and confirm data-residency terms.
- Inspect the effective eviction setting from the actual instance/configuration; do not
  rely on a marketing page or an application-side assumption.
- Fill the instance to a safe test threshold and prove writes fail without deleting
  revocation keys; never run destructive memory-pressure tests on production.
- Write unique sentinel keys, force a provider-supported restart/failover, and verify
  exactly which acknowledged writes survive.
- Perform a real backup restore into a separate disposable instance and measure RPO/RTO.
- Test TLS with the real CA chain and hostname verification, plus negative tests for an
  untrusted CA and hostname mismatch.
- Check cost ceilings, storage limits, backup retention, support/SLA and whether automatic
  plan upgrades can create unapproved spend.

Documentation reviewed:
- Upstash: eviction, durable storage, backup/restore, and TLS documentation.
- Aiven: Valkey memory/persistence, backups, SSL, and recovery documentation.
- Redis Cloud: eviction, persistence, remote backups, and TLS documentation.
- AWS: ElastiCache durability, snapshots/restore, eviction and in-transit encryption documentation.
