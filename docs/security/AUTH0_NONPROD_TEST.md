# Isolated Auth0 non-production validation

Status: prepared, not executed. No Auth0 tenant, credentials, or GitHub environment
secrets are created by this change.

## Isolation requirements

- Create a dedicated Auth0 **non-production tenant** and a dedicated API.
- Use a unique API Identifier as the audience; do not reuse a production API.\n- Configure the API to sign access tokens with RS256; verify that the tenant publishes the corresponding public signing key in JWKS.
- Create a Machine-to-Machine application authorized only for that test API.
- Grant only the client-credentials access needed to obtain an API access token.
- Do not use production users, applications, signing keys, or customer data.
- Keep the tenant in the intended EU region where available and record its region.
- Do not commit credentials, tokens, private keys, or authorization headers.

## GitHub environment configuration

Create a repository environment named `auth0-nonprod`, with deployment protection
appropriate for manual security testing. Add these environment variables:

- `OIDC_ISSUER`: exact issuer from the tenant's OpenID Connect discovery document,
  including its trailing slash where present.
- `OIDC_AUDIENCE`: exact API Identifier.
- `OIDC_JWKS_URL`: exact `jwks_uri` from the discovery document.

Add these environment secrets:

- `AUTH0_CLIENT_ID`
- `AUTH0_CLIENT_SECRET`

The workflow is manual-only and runs against this environment. It obtains a short-lived
client-credentials access token at runtime, validates discovery metadata and invokes
the application's OIDC dependency. It does not print or persist the token.

## Execution

1. Confirm all settings refer to the dedicated non-production tenant/API.
2. Run **Actions → auth0-nonprod-validation → Run workflow** on the
   `security/live-auth0-oidc-validation` branch.
3. Confirm discovery issuer and JWKS URI match exactly, the live token is accepted,
   and malformed Bearer credentials are rejected with HTTP 401.
4. Save only sanitized run evidence: timestamp, tenant region, workflow commit SHA,
   result, and signing-key `kid` values if separately inspected. Never save tokens.
5. For rotation validation, first record the currently active `kid`; use the Auth0
   Dashboard to rotate the non-production tenant key; run the workflow again and
   confirm the newly issued token validates with the new `kid`. Keep the old key
   available during the documented overlap period, then revoke it only after tokens
   signed with it have expired. Re-run the workflow after revocation.
6. Verify that a token signed by a removed key is rejected after the bounded JWKS
   cache lifetime. The application deliberately does not cache individual JWKs
   indefinitely; the JWKS-set cache is bounded to 300 seconds.
7. Record any failure as a blocker. A skipped test is not a pass.

## Safety and scope

This test proves a live Auth0-issued token can be validated against the configured
issuer, audience, and JWKS by the current application dependency. It does not prove
company membership, roles, permissions, tenant authorization, logout/revocation
behavior backed by Redis, or production readiness. Those remain separate gates.
