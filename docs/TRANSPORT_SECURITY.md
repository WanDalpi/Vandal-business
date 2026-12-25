# Transport security deployment guardrails

**Scope:** application-side configuration checks for PostgreSQL and Redis URLs.
These checks do not prove the negotiated TLS version, cipher suite, certificate
chain, hybrid post-quantum key exchange, or provider-side configuration.

## Environment policy

Set `APP_ENV` explicitly to one of `development`, `test`, `staging`, or
`production`. Unknown values fail closed.

- `development` and `test`: local service URLs may use plaintext where needed.
- The same PostgreSQL policy is enforced by Alembic before schema migrations, the one-time bootstrap-owner command through its shared database session factory, and the trusted account-lifecycle CLI.
- `staging` and `production`: PostgreSQL must use
  `postgresql+psycopg://...?...sslmode=verify-full`; Redis must use
  `rediss://...`.
- The application does not silently rewrite connection URLs or weaken TLS
  settings. A missing or weaker PostgreSQL `sslmode` is rejected.
- PostgreSQL `verify-full` validates both the certificate chain and hostname.
  If the provider uses a private CA, configure its documented CA bundle (for
  example, `sslrootcert`) in the connection URL or runtime trust store.
- The Redis client explicitly requires a trusted certificate and hostname
  verification for `rediss://` connections. Use provider-documented CA settings
  where required.

## Operational requirements

1. Set `APP_ENV=staging` or `APP_ENV=production` in the deployment platform.
2. Obtain TLS-enabled connection strings from the selected database and Redis
   providers; never copy credentials into source control or issue trackers.
3. Test successful connections and deliberate certificate/hostname failures
   in an isolated staging environment.
4. Treat the Redis token-revocation denylist as security state, not a disposable
   cache. Require a no-eviction policy, suitable persistence/HA guarantees,
   memory-capacity alerts, and a tested recovery procedure. A Redis eviction or
   data-loss event could otherwise make a revoked access token appear valid
   until its JWT expires. Verify these properties with the selected provider;
   a separate logical Redis database alone does not isolate memory eviction.
4. Record actual negotiated TLS versions, cipher suites, certificate identity,
   and (where supported) key-exchange group from the live connections.
5. For post-quantum readiness, separately verify whether the provider and TLS
   implementation negotiate a standardized hybrid post-quantum key exchange.
   A `rediss://` URL or PostgreSQL `verify-full` setting means authenticated
   TLS, not post-quantum TLS.

These checks are configuration guardrails only. They do not provision
infrastructure, create secrets, connect to services, or deploy the application.
