# Live staging infrastructure validation

The manual workflow `.github/workflows/staging-infrastructure-validation.yml` performs a read-only live PostgreSQL TLS check and a live Upstash Redis TLS/PING check. It does not write application data or change provider configuration.

Configure GitHub Actions Environment `staging` with:

**Secrets**
- `STAGING_DATABASE_URL`: `postgresql+psycopg://<runtime-role>:<secret>@<staging-db-host>:5432/<database>?sslmode=verify-full`
- `STAGING_REDIS_URL`: `rediss://default:<upstash-token>@<staging-redis-host>:<tls-port>/0`

**Variable**
- `STAGING_REDIS_DURABILITY_ATTESTED`: set to `true` only after the provider-side checklist below has been completed and evidence recorded. Leave unset/false until then.

Use the PostgreSQL provider CA bundle so `sslmode=verify-full` validates both certificate chain and hostname. For Redis, the script requires `rediss://`, certificate verification, hostname checking, and a successful live PING. Upstash TLS is enabled by default and cannot be disabled.

## Upstash durability evidence (operator gate)

The workflow deliberately does **not** query Redis OSS `INFO persistence`, `CONFIG GET save`, `appendonly`, or `maxmemory-policy`. Those are not the right durability contract for Upstash's provider-managed storage model. Upstash documents Durable Storage as always enabled, with writes persisted to block storage; paid plans add redundancy. Eviction is a separate Upstash setting and must remain disabled.

Before setting the attestation variable, an operator must verify and record in the staging evidence log:

1. Correct dedicated staging database and Frankfurt region.
2. Paid non-Free plan; record the selected plan and current cost.
3. Provider-managed Durable Storage is active (Upstash documents this as always enabled).
4. Upstash **Eviction is disabled** (do not confuse this with Redis OSS `maxmemory-policy`).
5. Daily backups are enabled; record the actual retention displayed in the console.
6. Application token/ACL is dedicated and limited to the commands required by the application; do not grant CONFIG/admin access for diagnostics.

The attestation variable is a controlled operator assertion, not an automated proof of the provider's internal disk or replication state. The live workflow proves the endpoint's TLS connectivity and authentication at run time, while the console evidence proves the selected provider configuration.

A green run does not prove a restore, failover, or long-term recovery. Perform a separate restore drill into a disposable isolated staging database containing synthetic data only. Never restore over the active staging database or copy production data.

See [Upstash Durable Storage](https://upstash.com/docs/redis/features/durability), [Eviction](https://upstash.com/docs/redis/features/eviction), [TLS/client connection](https://upstash.com/docs/redis/howto/connect-client), and [production backup checklist](https://upstash.com/docs/redis/help/production-checklist).
