# Pi account linking and session exchange — security design

**Status:** design only; no account-linking endpoint or session is implemented.
**Scope:** `hackathon/pi-next-vandal-business` only.
**Isolation:** this document must not be copied into, merged into, or deployed with `main` without separate owner approval.

## Current verified boundary

The Pi SDK access token is verified server-side against the fixed Pi Platform `/v2/me` endpoint. The current endpoint returns a verified Pi UID and username only. It does not create a VANDAL user, link identities, create an application session, select a company, or grant membership. Keep this boundary until every gate below is implemented and tested.

## Security decision

A Pi identity is an additional login identity, not a company authorization credential. A VANDAL account remains anchored to its existing OIDC identity (`issuer` + `subject`). A Pi UID must never be treated as an OIDC subject or used to bypass `get_current_user`, membership resolution, permission checks, or tenant RLS.

The linking operation must require simultaneous proof of:
1. A currently authenticated VANDAL account through the existing OIDC access-token validation path.
2. A fresh Pi SDK access token verified by the backend with Pi Platform.
3. An explicit confirmation by the authenticated user that the verified Pi identity is to be linked to the currently authenticated VANDAL account.

Do not link accounts by matching email, username, display name, or client-supplied UID. Do not let a Pi-only request create a VANDAL user or company.

## Proposed data model (not implemented)

Add a dedicated external identity table rather than overloading `users.issuer` / `users.subject`:

- `id`: UUID primary key.
- `user_id`: foreign key to the existing VANDAL user, with restrictive deletion semantics.
- `provider`: fixed allow-listed value `pi_network`.
- `provider_subject`: verified Pi UID; never accepted from the browser as authoritative.
- `verified_at`: server timestamp of the most recent successful Pi verification.
- `linked_at`: server timestamp.
- `created_at`: server timestamp.

Required constraints:
- Unique (`provider`, `provider_subject`) so one Pi identity cannot be linked to multiple VANDAL accounts.
- Unique (`user_id`, `provider`) for the MVP so a VANDAL account cannot silently accumulate multiple Pi identities.
- No role, company ID, permission, or membership fields on this identity record.
- Foreign keys and RLS must prevent cross-tenant identity disclosure; identity linking itself is user-scoped, not company-scoped.

The final migration must be additive, reversible where practical, and reviewed against the current PostgreSQL RLS policies and migration role.

## Proposed protocol (not implemented)

1. The Pi app starts a link attempt only after the user has authenticated through the existing VANDAL OIDC flow.
2. The backend creates a short-lived, single-use link intent bound to the authenticated internal user ID. Store only a cryptographic hash of a high-entropy random intent token. Include expiry, consumed timestamp, and a CSRF-safe binding to the browser session/origin.
3. The Pi SDK authenticates in the supported Pi Browser and returns its short-lived access token.
4. The browser sends the link intent and Pi access token to the backend over HTTPS with the existing VANDAL bearer token. The request model forbids extra fields.
5. The backend independently validates the VANDAL token, validates the link intent, verifies the Pi token against the fixed Pi `/v2/me` endpoint, and derives the Pi UID only from that verified response.
6. In one database transaction, lock and consume the intent, enforce both uniqueness constraints, create the external identity row, and write an audit event. Any conflict or failure rolls back the entire operation.
7. Return only a minimal linked status. Do not return or mint a new bearer token. The existing OIDC session remains the application session; the Pi identity is linked to it.
8. On later Pi-first sign-in, require a separate, deliberately designed session-exchange protocol with anti-replay controls. Never create a session merely because a Pi UID exists. Until that protocol is independently reviewed, Pi login remains identity verification only.

## Replay, abuse, and privacy controls

- Pi access tokens are secrets: never log, persist, reflect, or place them in URLs or browser storage.
- Link intents are random, short-lived, single-use, stored hashed, and consumed atomically.
- Apply rate limits to verification, link-intent creation, linking, and conflict paths.
- Use constant, non-enumerating conflict responses; do not reveal which VANDAL account owns a Pi UID.
- Require recent OIDC re-authentication for linking and unlinking if the existing OIDC flow supports it.
- Unlinking requires authenticated ownership, recent re-authentication, CSRF protection, and an audit event. It must not delete the VANDAL user or memberships.
- Record audit metadata (actor user ID, provider, event type, timestamp, outcome) but never raw Pi tokens or link-intent values.
- Fail closed if Pi verification, database transactions, rate limiting, or audit persistence is unavailable.
- Do not infer identity from email or username, and do not accept a company ID from the Pi client.

## Required automated tests before implementation is considered complete

- Missing, expired, malformed, replayed, and already-consumed link intents are rejected.
- Missing or invalid VANDAL OIDC credentials are rejected even when the Pi token is valid.
- Invalid, expired, oversized, malformed, or unavailable Pi verification fails closed.
- Client-supplied Pi UID, username, provider, user ID, role, company ID, or membership fields are rejected.
- A Pi UID already linked to another VANDAL account cannot be linked again.
- A VANDAL account cannot link a second Pi identity under the MVP constraint.
- Concurrent attempts cannot consume one intent twice or create duplicate identity rows.
- Linking never creates a VANDAL user, company, or membership and never changes roles.
- Existing tenant isolation and RLS tests continue to pass.
- Audit failure rolls back the identity link.
- Tokens and intent secrets do not appear in logs, responses, or persisted records.
- Unlinking revokes only the external identity association and does not alter company membership.
- A Pi identity alone never creates an application session.

## Release gates

No Mainnet, real payment, production data, paid infrastructure, production deployment, merge to `main`, or hackathon submission is authorized by this design. Pi Developer Console registration and Mainnet setup remain account-owner actions. The implementation must stay on the isolated hackathon branch and receive a separate review before any release decision.
