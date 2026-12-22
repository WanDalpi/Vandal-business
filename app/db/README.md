# Database setup (pre-staging)

The API requires a PostgreSQL database for account and company authorization.
It deliberately fails closed when `DATABASE_URL` is missing or does not use
the `postgresql+psycopg://` SQLAlchemy driver.

1. Provision PostgreSQL only in an explicitly approved environment.
2. Set `DATABASE_URL` in the hosting provider's secret/variable manager. Use
   TLS as required by the provider; never commit the URL or paste it into chat.
3. Run `alembic upgrade head` from the repository root.
4. Create the first owner from a trusted admin environment:

   ```bash
   python -m app.admin.bootstrap_owner \
     --issuer "https://YOUR-TENANT/" \
     --subject "YOUR-EXACT-OIDC-SUBJECT" \
     --company-name "Your Company GmbH" \
     --industry "Your industry"
   ```

   The command requires an interactive `BOOTSTRAP-OWNER` confirmation. The
   issuer and subject must be copied from the identity provider's trusted
   admin console. Do not use email as the identity key. Record the generated
   company UUID in the company's secure admin records.

5. Disable or remove bootstrap access after the first owner is provisioned.
   User and membership changes must be performed by a separately authorized
   administrative workflow; no public self-registration endpoint exists.

## Current authorization behavior

- Internal users are matched by the exact pair `(iss, sub)`.
- Disabled accounts are denied even when the external JWT remains valid.
- Active memberships are resolved from the database, never from token or
  request role claims.
- Company access is checked on every company-scoped route.
- Employees can generate drafts and read their company profile.
- Only owner/admin can read the company member roster.
- If a user has more than one active company membership, the request must
  specify `company_id`; a foreign company returns a non-enumerating 404.
- Draft company context is loaded from the authorized database company, not
  supplied by the request.

This is the initial authorization foundation, not a completed enterprise
security program. PostgreSQL row-level security, rate limiting, audit events,
account lifecycle administration, invite flows, and production operations
remain separate review items.
