# Pi account linking and session exchange — security design

**Status:** isolated MVP backend account-linking API and first OIDC/Pi linking UI implemented; live callback/runtime verification, Pi-first session exchange, and AI demo remain pending.
**Scope:** `hackathon/pi-next-vandal-business` only.
**Isolation:** this document and all related code must not be copied into, merged into, or deployed with `main` without separate owner approval.

## Current verified boundary

The Pi SDK access token is verified server-side against the fixed Pi Platform `/v2/me` endpoint. The verification endpoint returns a verified Pi UID and username for display/verification only. It does not create a VANDAL user, application session, company, or membership.

The account-linking MVP additionally requires an authenticated VANDAL user, a short-lived link intent, a fresh Pi access token verified by the backend, and explicit confirmation. A successful link associates the verified Pi UID with the already-authenticated VANDAL user. It returns no new bearer token and does not grant workspace access.

## Implemented MVP

- Dedicated `pi_identity_links` table with UUID primary key, VANDAL `user_id` foreign key, SHA-256 hash of the pending intent token, optional verified `pi_uid`, expiry/consumption timestamps, and linked/created timestamps.
- No Pi username or raw Pi access token is persisted.
- Partial unique indexes prevent more than one pending link per VANDAL user, more than one linked Pi identity per VANDAL user, and reuse of a Pi UID across users.
- Check constraints enforce hash length and consistent pending/linked states.
- Migration `0018_pi_identity_links` enables and forces RLS, with a user-scoped policy using `app.user_id`; it revokes PUBLIC and conditionally grants the runtime `vandal_app` role the required table privileges.
- `GET /api/pi/auth/link-status` reports only whether the currently authenticated VANDAL user has a linked Pi identity; it never grants workspace access.
- `POST /api/pi/auth/link-intent` requires the existing authenticated VANDAL user and stores only a hash of a random, short-lived intent.
- `POST /api/pi/auth/link` requires the authenticated VANDAL user, an intent, a valid Pi token, and `confirm=true`; the Pi UID is derived only from the verified Pi Platform response.
- Request models reject extra client-supplied identity/authorization fields. Link conflicts return a generic conflict response.
- The link response explicitly reports `workspace_access=false` and instructs the client to continue using the existing authenticated VANDAL session.

## Explicitly not implemented

- Successful Pi linking now writes an append-only `pi_identity_link_audit_events` row in the same transaction as the identity association. The record contains the VANDAL user ID, event type, outcome, provider, and timestamp; it deliberately excludes raw Pi UID, access token, and intent. Failed link attempts record a minimal reason code (`reason_code`) without tokens, Pi UIDs, or exception text; audit persistence is best-effort on rejection paths, while successful link and success-audit writes remain atomic.
- No Pi-first login or session-exchange protocol exists.
- No Pi identity can create a VANDAL account, company, membership, role, or workspace permission.
- No unlink endpoint or re-authentication flow exists.
- The first OIDC login and Pi-link confirmation UI is now implemented in `/pi-app/`; it still requires the Pi app's Auth0 callback URL to be allowlisted and a live Pi Sandbox runtime test.
- No real AI request, OpenAI call, payment flow, Mainnet integration, or production deployment is enabled.

## Security decision

A Pi identity is an additional verified identity, not a company authorization credential. A VANDAL account remains anchored to its existing OIDC identity (`issuer` + `subject`). A Pi UID must never be treated as an OIDC subject or used to bypass `get_current_user`, membership resolution, permission checks, or tenant RLS.

The linking operation must require simultaneous proof of:
1. A currently authenticated VANDAL account through the existing OIDC access-token validation path.
2. A fresh Pi SDK access token verified by the backend with Pi Platform.
3. Explicit confirmation by the authenticated user that the verified Pi identity is to be linked to the currently authenticated VANDAL account.

Do not link accounts by matching email, username, display name, or client-supplied UID. Do not let a Pi-only request create a VANDAL user or company.

## Data model and constraints

The MVP uses a dedicated `pi_identity_links` table rather than overloading `users.issuer` / `users.subject`:

- `id`: UUID primary key.
- `user_id`: foreign key to the existing VANDAL user, with restrictive deletion semantics.
- `token_hash`: SHA-256 hash of the pending link intent; raw intent is never stored.
- `pi_uid`: nullable until the intent is successfully consumed; then set only from the verified Pi response.
- `expires_at`, `consumed_at`: intent lifecycle.
- `linked_at`, `created_at`: server timestamps.

The migration applies forced RLS and a user-scoped policy. Unique partial indexes enforce one pending intent and one linked identity per VANDAL user, plus global uniqueness of a non-null Pi UID. No role, company ID, permission, or membership fields exist on this identity record.

## Implemented linking protocol

1. The user authenticates through the existing VANDAL OIDC flow.
2. The backend creates a short-lived, single-use intent bound to the authenticated internal user ID and stores only its SHA-256 hash.
3. The Pi SDK authenticates in the supported Pi Browser/Sandbox environment and returns its short-lived access token.
4. The browser sends the intent and Pi access token to the backend over HTTPS with the existing VANDAL bearer token and explicit `confirm=true`.
5. The backend independently validates the VANDAL identity, validates and consumes the intent, verifies the Pi token against the fixed Pi `/v2/me` endpoint, and derives the Pi UID only from that verified response.
6. Database constraints prevent duplicate or conflicting links. The operation does not create a new VANDAL session.
7. The API returns a minimal linked status with `workspace_access=false`; the existing OIDC session remains the application session.

Success-audit persistence is atomic with linking and rollback is covered by tests. Failure audit is best-effort after rejected attempts; a failure to persist a rejection audit does not change the original safe API response.

## Future protocol — not implemented

Any later Pi-first sign-in must use a separate, deliberately designed session-exchange protocol with anti-replay controls, explicit account resolution, recent proof of possession, and independent security review. Never create a session merely because a Pi UID exists. Until that work is complete, Pi login remains identity verification and account linking only.

## Replay, abuse, and privacy controls

- Pi access tokens are secrets: never log, persist, reflect, or place them in URLs or browser storage.
- Link intents are random, short-lived, single-use, stored hashed, and consumed atomically.
- Apply dedicated distributed Redis rate limits to Pi verification (10/minute per client address), link-intent creation (5/minute), and linking (10/minute); the limiter fails closed if Redis is unavailable. The global API limiter remains in place for other routes.
- Use constant, non-enumerating conflict responses; do not reveal which VANDAL account owns a Pi UID.
- Require recent OIDC re-authentication for linking and unlinking if the existing OIDC flow supports it.
- Unlinking, when implemented, must require authenticated ownership, recent re-authentication, CSRF protection, and an audit event. It must not delete the VANDAL user or memberships.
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
- Audit persistence failure rolls back the identity link because both writes share one transaction.
- Tokens and intent secrets do not appear in logs, responses, or persisted records.
- Unlinking revokes only the external identity association and does not alter company membership, once implemented.
- A Pi identity alone never creates an application session.

## Jury/demo readiness gates

- Green CI, including migration upgrade/downgrade and isolated PostgreSQL backup/restore.
- Auth0 callback URL allowlisted for `/pi-app/`, plus working VANDAL OIDC sign-in and Pi account-linking UI verified in the supported Pi Sandbox.
- Formal audit event for link success/failure, with tests.
- A safe, deterministic AI demo using synthetic data and mocked or explicitly authorized AI access.
- Clear screenshots, setup instructions, architecture/security summary, and a short demo script.
- No real customer data, no production credentials, no paid resources, no real payments, and no Mainnet claims unless separately approved.

No merge to `main`, staging deployment, production deployment, or integration into the main VANDAL BUSINESS project is authorized by this document. The hackathon workstream remains isolated until the owner separately approves any next step.

## Official references

- https://developers.minepi.com/docs/authenticate-user/Authentication
- https://developers.minepi.com/docs/api-reference/Platform
- https://developers.minepi.com/docs/api-reference/SdkReference
