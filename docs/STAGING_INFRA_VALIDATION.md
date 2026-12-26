# Live staging infrastructure validation

The manual workflow `.github/workflows/staging-infrastructure-validation.yml` performs read-only checks against staging PostgreSQL and Redis. It does not write application data or change provider configuration.

Configure the GitHub Actions Environment `staging` with two secrets:

- `STAGING_DATABASE_URL`: `postgresql+psycopg://<runtime-role>:<secret>@<staging-db-host>:5432/<database>?sslmode=verify-full`
- `STAGING_REDIS_URL`: `rediss://:<secret>@<staging-redis-host>:<tls-port>/<db>`

Use the provider's CA bundle for PostgreSQL so `sslmode=verify-full` validates both the chain and hostname. Redis uses mandatory certificate verification and hostname checking.

The check verifies:

- A live PostgreSQL connection negotiated TLS 1.2 or 1.3, using `pg_stat_ssl` for the current connection.
- Redis accepts a TLS connection and responds to PING.
- Redis reports `maxmemory-policy=noeviction`.
- Redis persistence is active through AOF, or through a readable RDB save schedule with a successful last background save.

The workflow fails closed when provider ACLs prevent it from verifying persistence settings. Do not grant broad administrative access just to make the check pass; use provider-side configuration evidence if the managed service intentionally hides those settings.

Run manually after the staging secrets are configured. A green run verifies the connected staging endpoints at that time; it does not prove HA/failover, backup recovery, or long-term durability. Those require separate provider-level drills.
