# ADR 0003: Pi Mainnet identity and Pioneer access

- Status: Proposed — mandatory before Pi Mainnet listing
- Date: 2026-12-31
- Scope: Pi Next submission and Mainnet-compliant Pi app authentication

## Context

The current Pi prototype requires a VANDAL/Auth0 OIDC login first, then asks the user to authenticate with Pi and link the two identities. This is a useful development proof of identity separation, but it does not meet the published Pi Mainnet Listing Requirement that apps use Pi Authentication only and prohibit other login methods.

Pi Next also explicitly lists PiNet integration among the required app-submission items. The current branch has not yet verified PiNet integration.

## Decision direction

The Pioneer-facing Pi app must use Pi Authentication as its sole sign-in method. Auth0 must not appear as an alternative or prerequisite Pioneer login in the Mainnet app.

Pi authentication proves control of a Pi identity only. It must never automatically grant company membership, role, tenant access, or access to customer data.

## Required server-side authentication sequence

1. Browser calls `Pi.authenticate` using the official Pi SDK and requests only the minimum required scopes.
2. Browser sends the short-lived Pi access token to a dedicated VANDAL session-exchange endpoint over HTTPS.
3. Server validates the token against the fixed Pi Platform `GET /v2/me` endpoint. UID and username are taken only from the verified response; browser-supplied UID/username are ignored.
4. Server resolves the verified Pi UID to a stable VANDAL user identity. First-time authentication may create a minimal user identity only; it must not create a company membership or role.
5. Server issues a short-lived first-party API access token signed with a dedicated asymmetric key (RS256), with fixed issuer/audience, expiry, issued-at, unique JTI and explicit token type. The signing key is stored only in deployment secrets; the verifier uses a pinned/configured public key. Do not reuse Auth0 signing material.
6. Existing API authorization continues to resolve the authenticated user and require explicit company membership/permissions. PostgreSQL RLS context must be set from the verified VANDAL user identity, never from request data.
7. Token revocation and key rotation must be supported. Fail closed if Pi verification, signing configuration, revocation storage or user resolution is unavailable.

## Identity and account migration

- A Pi UID is a provider identity, not a company role.
- Use a unique database constraint for the Pi UID-to-VANDAL-user mapping.
- Existing Auth0 users must not be silently matched by username, email, display name or other unverified profile data.
- If an existing business account must be migrated, require explicit proof of control of both the existing VANDAL identity and the Pi identity in a controlled migration/linking flow. The resulting Mainnet Pioneer login must then be Pi-only.
- New Pi-authenticated users receive no company data by default. They join a company only through an owner/admin-authorized invitation or provisioning flow bound to that exact VANDAL user ID.
- Employees must retain least-privilege permissions. An invitation must never allow a client to choose its own company role.

## Security and test requirements

- Invalid, expired, oversized and revoked Pi access tokens are rejected.
- The backend verifies the Pi token with the fixed provider endpoint; no user-controlled URL or redirect is accepted.
- Raw Pi access tokens are never logged or stored.
- UID spoofing, duplicate linking, cross-user linking and cross-tenant access are rejected.
- First login creates no membership, role, company or workspace access.
- Pi user A cannot access Pi user B's identity or company data.
- Missing signing keys, invalid key material, Redis/revocation outage and Pi API outage fail closed.
- Internal VANDAL API tokens validate only the dedicated issuer, audience, token type, algorithm and key ID.
- Tests use synthetic identities and mocked Pi API responses; no production credentials or real user data.

## PiNet and transactions

- PiNet integration is a separate required submission gate and must be configured and verified against the official Pi Developer Console instructions.
- If the app offers any transaction, it must be Pi-only under the Mainnet Listing Requirements.
- If VANDAL charges for a plan or service, implement Pi U2A payment with server-side approval and completion, idempotency, replay protection, transaction verification and audit. Never trust a browser callback as proof of payment.
- Do not claim payment support until the complete Sandbox lifecycle has passed end-to-end tests. No real payment or paid resource is authorized by this ADR.

## Rollout boundary

- Implement and test only on `hackathon/pi-next-vandal-business`.
- Keep the current Auth0 + Pi-link flow clearly marked development-only until Pi-only sign-in is implemented and verified.
- Do not change `main`, production identity settings, paid resources, or deploy without the required separate approval.
