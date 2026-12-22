# Railway staging deployment

## Scope

This configuration is for a non-production Railway Staging service only.
It does not create a Railway project, connect a GitHub repository, provision a
database, configure an identity provider, or deploy the application.

## Runtime

- Python 3.11+
- FastAPI application: `app.main:app`
- Start command is defined in the repository-root `railway.json`.
- Railway supplies the listening port through `PORT`.

## Required Staging variables

Configure these in Railway's Staging environment only, using the Railway
variable manager (never commit their values):

- `OPENAI_API_KEY`
- `OPENAI_MODEL` (optional; application default may be used)
- `OIDC_ISSUER`
- `OIDC_AUDIENCE`
- `OIDC_JWKS_URL`
- `OIDC_ALLOWED_CLIENT_IDS` (comma-separated allowlist of approved VANDAL client IDs)

Use the exact issuer and JWKS URL from the identity provider's OIDC discovery
document. Require HTTPS. Configure the provider to issue RFC 9068 JWT access
tokens with `typ=at+jwt` (or `application/at+jwt`); the generic `typ=JWT`
profile is intentionally rejected by the hardened verifier. The API audience
must be distinct from every allowed client ID. Do not copy production
credentials into Staging.

## Deployment gates

1. Complete and review OIDC token hardening, database-backed account lifecycle,
   server-side roles/permissions, and cross-tenant isolation tests. Review and
   merge the security and Railway changes through GitHub pull requests only
   after all required CI checks and security review pass.
2. Create/connect a Railway Staging environment manually.
3. Configure Staging variables in Railway; never put secrets in GitHub files,
   build arguments, URLs, or chat.
4. Deploy only the Staging branch after the deployment owner explicitly
   approves the first deployment.
5. Verify the public health endpoint, valid and invalid access-token behavior,
   authorization boundaries, cross-tenant denial, provider outage behavior,
   and application logs using synthetic test accounts and data.
6. Keep Production disconnected/disabled until a separate explicit approval.

## Current limitations

- No database or persistent customer data store is implemented yet.
- OIDC authenticates an operator but does not yet implement roles, company
  membership, tenant isolation, or customer-level authorization.
- The root health endpoint is intentionally minimal and must not expose
  configuration or secrets.
- Railway Free quotas and current billing rules must be verified in the
  Railway dashboard before connecting a service. Do not enable paid usage or
  add a payment method without explicit approval.
