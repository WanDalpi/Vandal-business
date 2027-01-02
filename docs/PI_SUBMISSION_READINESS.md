# Pi Next Hackathon — Submission Readiness

**Workstream:** VANDAL Business Workspace  
**Branch:** `hackathon/pi-next-vandal-business`  
**Deadline recorded in the project plan:** 2027-01-06 08:59 Europe/Berlin  
**Last reviewed:** 2026-12-31

This checklist separates repository implementation from owner-side provider setup and manual evidence. A green CI run is not proof of a live Pi Browser flow. The official Mainnet Listing Requirements are stricter than a generic OAuth integration: they require Pi Authentication as the app login method and Pi-only transactions. Pi Next also explicitly requires PiNet integration.

## Implemented in the isolated branch

- [x] Pi-specific responsive workspace entry point at `/pi-app/`.
- [x] Pi Browser SDK authentication uses operator-controlled Sandbox/Mainnet mode (`PI_APP_SANDBOX`, default fail-safe to Sandbox); standard-browser Pi Sign-in initializes the SDK per Pi's documented OAuth helper.
- [x] Pi Sign-in callback path for ordinary-browser visitors, with cryptographically random CSRF state, immediate fragment cleanup, server-side `/v2/me` verification and no retention of the Pi provider token. It remains disabled until the Developer Portal domain validation key, client ID and exact verified-domain redirect URI are configured.
- [x] Server-side Pi access-token verification against the fixed Pi Platform `/v2/me` endpoint.
- [x] Public `/validation-key.txt` endpoint serves only the operator-provided Pi domain verification value; it returns 404 when unset and rejects multiline values.
- [x] Pi-only Pioneer sign-in in the Pi workspace; the Pi app UI no longer loads or offers Auth0.
- [x] Dedicated 10-minute first-party RS256 session with a separate issuer, audience, key ID and token-use claim; the verifier pins the configured RSA public key and checks revocation.
- [x] First Pi sign-in provisions only a minimal VANDAL user row using the verified Pi UID; no email/profile matching, company, membership, role or workspace grant.
- [x] A dedicated RLS policy allows only the verified Pi issuer/subject to provision its own identity row.
- [x] Company owners/admins can issue single-use, hashed invitations bound to a verified Pi UID; acceptance requires the matching Pi-only session and creates only the explicitly invited membership. Admin invitations remain owner-only.
- [x] Existing tenant authorization and RLS continue to resolve the user from verified issuer/subject; Pi session user ID is cross-checked against the database row.
- [x] Pi UID-bound invitation API and UI: owner/admin creation, owner-only admin invitations, one-use hashed token, exact Pi UID matching, expiry/revocation/replay checks, tenant RLS and audit events. The Pioneer can retrieve only their own verified UID, accept a token from the intended Pi account, and view the assigned company role. Invitation lists are manager-only at both API and RLS layers.
- [x] Existing Auth0 + Pi-link endpoints remain in the API for the non-Pi VANDAL surface but are not used by the Pioneer-facing Pi app.
- [x] Existing tenant-authorized live draft endpoint wired behind the default-off `PI_APP_LIVE_AI_ENABLED` operator flag.
- [x] Local multilingual deterministic demo, clearly labelled as a simulation.
- [x] Complaint demo increment: classification, operator-review priority, missing-information checklist, safe internal steps, risk guardrail and multilingual draft.
- [x] Jury demo script updated to distinguish local simulation from live AI.
- [x] Live draft UI now exposes the existing authorized decision-run review endpoint for approve, needs-info or reject; the response explicitly keeps customer messaging unsent.

## Automated validation

- [x] GitHub Actions run `53016167009` for commit `d79461d0` completed successfully: **420 passed, 1 skipped**.
- [x] GitHub Actions run `53021147227` for commit `b3a877e4` completed successfully: **436 passed, 1 skipped**, including browser JavaScript validation, migration graph, PostgreSQL migration upgrade/downgrade, least-privilege runtime grants and isolated PostgreSQL backup/restore.
- [x] GitHub Actions run `53021901710` for commit `a887666e` completed successfully: **443 passed, 1 skipped**, including direct PostgreSQL RLS tests for Pi invitation visibility, manager-only creation, exact-UID acceptance, terminal state and employee denial, plus isolated backup/restore.
- [x] GitHub Actions run `53022685427` for commit `401cabbe` completed successfully: **445 passed, 1 skipped**, including Pi domain-verification endpoint/configuration checks, Pi Sign-in SDK initialization and the full PostgreSQL/backup validation chain.
- [x] GitHub Actions run `53021282157` for commit `4e7f83fa` completed successfully: **438 passed, 1 skipped**, including malformed invitation validation, disabled Pi identity rejection, and the requirement that non-Pi sessions cannot retrieve Pi UID data.
- [x] Browser JavaScript validation, migration graph, PostgreSQL migration upgrade/downgrade, and isolated PostgreSQL backup/restore all passed on that run.
- [x] Pi-only session, first-login provisioning, key mismatch/revocation, and unauthenticated PiNet public-preview assertions were included in the passing test suite.
- [x] GitHub Actions run `53302018220` (run 1919) for the first-workspace bootstrap completed successfully: **458 passed, 1 skipped**; PostgreSQL migration upgrade/downgrade, browser JavaScript validation, RLS integration tests and isolated backup/restore all passed.
- [x] GitHub Actions run `53016258141` for the PiNet manual-verification checklist update completed successfully.
- [x] GitHub Actions run `53016440056` for the listing-assets draft commit `3082979e` completed successfully.
- [ ] Generate a dedicated RSA key pair and configure `PI_SESSION_PRIVATE_KEY`, `PI_SESSION_PUBLIC_KEY` and `PI_SESSION_KEY_ID` in the isolated test environment; see `PI_SESSION_KEY_SETUP.md`. No keys are committed to the repository.

## First-workspace owner onboarding

- [x] Added the explicit Pi-session-only endpoint `POST /api/pi/workspace/first`. The request accepts company name, industry and description only; user ID, Pi UID, role and tenant context are derived server-side.
- [x] The handler locks the authenticated user row, rejects an existing active membership, and commits the company, initial owner membership and `company.created` audit event atomically.
- [x] Migration `0023_pi_first_workspace` narrows the company INSERT RLS policy to an active user whose Pi issuer and subject match the transaction-local authenticated identity and who has no active membership.
- [x] Added a dedicated distributed Redis limit of 3 requests per minute, unit tests for authorization and duplicate membership, PostgreSQL RLS positive/negative tests, and an explicit first-workspace form in the Pi app. Existing one-time invitation acceptance remains available.
- [x] Pi sign-in itself remains unchanged: it creates only the VANDAL user row and does not create a company or assign a role.
- [x] Automated CI for the first-workspace bootstrap passed in run 1919: 458 passed, 1 skipped, including PostgreSQL RLS and backup/restore validation.
- [ ] End-to-end Pi Browser Sandbox verification remains pending. Do not mark this flow as production-ready until the owner-side Sandbox test passes.
- Tracking: [issue #185](https://github.com/WanDalpi/Vandal-business/issues/185).

## Critical Mainnet compliance blockers

- [ ] **Verify Pi-only sign-in and invitation flow end to end.** The code path now uses Pi Authentication as the sole Pioneer-facing login method, but it is not ready for Mainnet until the dedicated RSA keys are configured, migrations are applied in the isolated environment, the Pi Browser Sandbox flow passes manual verification, and the short-lived VANDAL session is proven to be revoked/expired correctly. Preserve tenant security by requiring an explicit invitation/membership flow; never grant a company role merely because a Pi identity authenticated.
- [ ] **Complete PiNet portal registration and verification.** The app now exposes a public preview before authentication so ordinary browsers can view its interface without Pi SDK access. Official PiNet setup is portal-side: the app must first be listed in the Ecosystem App, then its owner registers a PiNet subdomain under the verified app domain in Developer Portal. This cannot be completed in repository code and remains an owner-side gate.
- [ ] Confirm whether the app offers any paid service or other transaction. If it does, every transaction must be Pi-only under Mainnet Listing Requirements. Pi payments are strongly aligned with Pi Next and should be implemented server-authoritatively if monetization is part of the submitted product; do not claim payments until end-to-end verified.

## Owner-side Pi and identity verification

- [ ] Confirm Pi Developer Web Console app registration and the exact Sandbox URL.
- [ ] Enable Pi Sign-in in the Developer Portal, verify the submitted app domain by setting its provided validation value as `PI_DOMAIN_VALIDATION_KEY`, and register the exact HTTPS redirect URI. Configure `PI_SIGNIN_CLIENT_ID`, `PUBLIC_APP_URL`, and `PI_SIGNIN_REDIRECT_URI`; the OAuth client ID and domain verification file are public, never secrets. Keep `PI_APP_SANDBOX=true` for Sandbox and explicitly set it to `false` only for a verified Mainnet app.
- [ ] In Sandbox, verify Pi Sign-in redirect/callback, state mismatch rejection and fragment cleanup; then verify `/api/pi/auth/me` returns only the caller's own Pi UID; use that verified UID for a company-owner invitation; accept with the same Pi account; reject a different Pi account, expired/revoked/replayed tokens, and admin-role escalation.
- [x] Prepare the factual app listing copy and owner-completion privacy-policy checklist in `PI_LISTING_ASSETS_DRAFT.md`.
- [ ] Confirm all team members have individually registered for Pi Next in Developer Web Console; only one team member submits the app.
- [ ] Open the app in Pi Browser/Sandbox and complete the full manual checklist in `PI_SANDBOX_MANUAL_VERIFICATION.md`.
- [ ] Verify cancel, confirm, refresh, second-account isolation, duplicate-link rejection and failure recovery with synthetic accounts only.
- [ ] Capture safe evidence: branch, commit, environment labels and pass/fail results only. Never capture tokens, secrets or raw Pi UIDs.

## Pi identity-bound company invitations

- A Pi user can retrieve only their own verified UID from `GET /api/pi/auth/me`.
- An owner/admin creates an invitation with `POST /api/companies/{company_id}/pi-invitations`, supplying that UID and the requested role. The raw invitation token is returned once; only its SHA-256 hash is stored.
- The intended Pioneer accepts with `POST /api/pi/invitations/accept` while authenticated using the matching Pi identity. The token is one-use and expires after 72 hours.
- Admin invitations are owner-only. Acceptance never grants any additional role beyond the exact role in the invitation.
- The owner-facing Team & access panel and Pioneer invitation acceptance form are implemented; Pi Browser manual verification remains outstanding. Share the UID and invitation token only through a trusted channel.

## Live AI and end-to-end business workflow

- [ ] Keep `PI_APP_LIVE_AI_ENABLED=false` unless the owner explicitly approves provider spend and a spending limit.
- [ ] Provision a synthetic company and least-privilege test membership in the isolated non-production environment.
- [ ] If spend is approved, run one live complaint draft through the tenant-authorized VANDAL workflow; verify company context, approved sources, quality warnings, saved draft, human approval state and `sent=false`.
- [ ] Verify owner/admin can record approve/needs-info/reject for the saved decision run and confirm no customer message is sent. The current review control records the internal decision only; editing the saved draft and dispatching replies are not implemented.
- [ ] Do not describe the local rules-based complaint demo as live AI or as connected to real order records.

## Pi payments

- [ ] No server-authoritative Pi payment lifecycle is implemented in this prototype yet.
- [ ] Confirm whether a payment flow is actually required for this app's intended hackathon submission and whether a meaningful in-app Pi utility/payment is part of the final scope.
- [ ] If included, implement server-side create/approve/complete/cancel and incomplete-payment recovery, provider verification, idempotency, audit and tests before enabling any real transaction.
- [ ] Never trust client-side payment callbacks as proof of payment. Keep all payment secrets server-side and use Sandbox for verification.

## Submission assets

- [ ] Confirm final English app name: **VANDAL Business Workspace**.
- [ ] Finalize a concise, accurate English description focused on the utility available inside the Pi ecosystem.
- [ ] Create and approve an original app logo; the current lettermark is only a UI placeholder.
- [ ] Validate and publish the complete privacy policy; the current privacy page is a prototype notice.
- [ ] After Ecosystem App listing, register the PiNet subdomain in Developer Portal and verify the ordinary-browser public preview plus Pi Browser deep-link/authentication behavior.
- [ ] Capture current, genuine Pi Sandbox screenshots; do not use simulated screens as proof of live authentication.
- [ ] Record and publish a public demo video of at most 3 minutes, following `PI_HACKATHON_JURY_DEMO.md`.
- [ ] Recheck all listing fields, screenshots, links and app functionality in Pi Developer Web Console.

## Release and safety boundaries

- [x] Keep all hackathon work isolated from `main`.
- [x] Render service `vandal-business-pi-testnet` is configured with auto-deploy disabled; pushing this branch does not automatically deploy it.
- [ ] Do not trigger a Render deployment, change Auth0/Pi console settings, enable paid AI, make a real Pi payment, merge, or submit the application without the owner's separate approval.
- [ ] Final submission is performed by the account owner after the checklist and demo evidence are reviewed.

## Definition of ready to submit

The app is ready only when the Pi Sandbox flow is manually verified, the demo tells the truth about simulated versus live behavior, required listing/privacy assets are complete, the public demo video is available, all relevant CI checks are green, and the account owner has reviewed the exact submission. A payment feature is not to be claimed unless it is implemented and verified end to end.
