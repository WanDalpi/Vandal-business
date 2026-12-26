# Isolated Auth0 non-production RFC 9068 validation

Status: prepared, not executed. This workflow is manual-only and must use the
dedicated development/non-production Auth0 tenant. It does not deploy the app.

## Auth0 API configuration

For the VANDAL BUSINESS API:

- Identifier (audience): `https://api.vandal-business.com`
- JWT signing algorithm: `RS256`
- JWT Profile: **RFC 9068**
- Client Access: `Per-app authorization`
- Authorize only the dedicated `VANDAL BUSINESS` Machine-to-Machine application
  for this API, with only the minimum permissions required.

The RFC 9068 profile is required by the hardened resource-server verifier:
it checks `typ=at+jwt` (or `application/at+jwt`), RS256, `kid`, exact
issuer and audience, `exp`, `sub`, `iat`, `jti`, and `client_id`.
The M2M client ID must be explicitly allowlisted.

## GitHub environment

Create or use the repository environment named `auth0-nonprod`. Add these
environment variables:

- `OIDC_ISSUER`: exact `issuer` from the tenant's
  `/.well-known/openid-configuration` document, including its trailing slash.
- `OIDC_AUDIENCE`: `https://api.vandal-business.com`.
- `OIDC_JWKS_URL`: exact `jwks_uri` from the same discovery document.
- `OIDC_ALLOWED_CLIENT_IDS`: the Client ID of the dedicated VANDAL BUSINESS
  Machine-to-Machine application. Do not use the Auth0 Global Client ID.

Add these environment secrets:

- `AUTH0_CLIENT_ID`: Client ID of that same M2M application.
- `AUTH0_CLIENT_SECRET`: Client Secret of that same M2M application.

The workflow checks that the M2M client ID is allowlisted. Never place secrets,
access tokens, private keys, or authorization headers in repository files or logs.

## Execution

1. Confirm the API profile is RFC 9068 and signing algorithm is RS256.
2. Confirm the M2M application is authorized for this API through per-app access.
3. Populate the GitHub environment variables and secrets above.
4. After PR #78 is merged, run **Actions → auth0-nonprod-validation → Run workflow**
   on the default `main` branch. The workflow is manual-only and must be present on
   the default branch before GitHub can dispatch it.
5. Require a real pass. A skipped test is not a pass.

The workflow starts a disposable Redis 7 service because the hardened verifier
checks the shared token-revocation store on every authenticated request. It obtains
a short-lived M2M access token at runtime, validates it against the configured
issuer, audience, JWKS and allowlisted client ID, and verifies malformed Bearer
credentials are rejected with HTTP 401.

This test does not prove browser login/callback handling, user MFA, company roles,
tenant isolation, hosted Redis durability, production TLS, backup recovery, or
production readiness. Those remain separate gates.
