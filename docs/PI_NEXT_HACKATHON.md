# VANDAL BUSINESS — Pi Next Hackathon Workstream

**Status:** isolated prototype workstream; not submitted, not deployed, not merged.
**Branch:** `hackathon/pi-next-vandal-business`
**Base:** `main`
**Target event:** Pi Next 2026 — 200,000 USDT total prize pool.
**Final deadline:** 2027-01-05 23:59 PST / 2027-01-06 07:59 UTC (08:59 Berlin).

## Product

**VANDAL Business Workspace** is a Pi-native, multilingual AI business employee for small businesses and solo operators. It helps users understand incoming customer requests, prepare replies, and use approved company knowledge. It does not send messages or perform external actions without explicit human approval.

The Pi app is a separate entry point and identity boundary. It must not reuse the existing Auth0 browser login or weaken the current VANDAL API's OIDC controls.

## Hackathon MVP (time-boxed)

1. Pi-native entry: Pi SDK authentication; server verifies the Pi access token with Pi Platform API before issuing an app session.
2. Business workspace: clear overview, language selection, task composer, draft preview, sources and approval state.
3. One end-to-end business workflow: submit a customer message, generate a multilingual reply draft using the existing VANDAL employee capability, return review metadata and source references.
4. Pi payments: implement only after backend payment create/complete/cancel endpoints and server-side verification are available. No client-side trust; no real charge in prototype mode.
5. Submission package: English app name and description, original logo, privacy policy, screenshots, PiNet integration, and a public demo video of at most 3 minutes.

## Architecture and isolation

- Keep all Pi-specific UI and adapter code under `pi_app/` and Pi-specific backend code under a separately reviewed module.
- Do not modify the existing Auth0 SPA login, OIDC issuer/audience/client allowlist, tenant RLS policies, production data, or existing staging service for this workstream.
- Pi authentication is a separate identity provider. Verify the SDK access token server-side against Pi's `/me` endpoint; map the verified Pi UID to an internal app identity. Never trust a browser-supplied username/UID.
- Preserve company membership and tenant checks. A Pi UID alone must not grant access to any company.
- Keep secrets server-side. Never store Pi access tokens, API keys, or payment credentials in browser storage or source control.
- All generated customer communications remain drafts with human approval; no autonomous sending.
- Use Pi sandbox while developing. Mainnet is a release gate requiring owner approval and Pi developer-console setup.
- No paid infrastructure, production data, production deployment, merge, or hackathon submission without explicit approval.

## Current implementation state

- [x] Created an isolated Git branch from `main`.
- [x] Added this scope and architecture record.
- [x] Build the standalone responsive Pi workspace UI prototype (no live business data).
- [x] Add server-side Pi access-token verification against the fixed Pi Platform `/v2/me` endpoint; reject invalid tokens and fail closed on upstream errors.
- [x] Connect the Pi app login to the verification endpoint; client-supplied UID/username is not trusted and the access token is not persisted.
- [x] Add a secure app-session exchange that maps only the server-verified Pi UID to a dedicated short-lived VANDAL RS256 session. Verified Pi identity alone grants no workspace or tenant access.
- [x] Add a separate, explicit first-workspace bootstrap for a Pi-only user with no active membership; company, initial owner membership and audit event are created atomically under a dedicated RLS policy.
- [x] Keep UID-bound invitations as the alternate way to join an existing company; invitation acceptance remains bound to the exact verified Pi UID.
- [x] Wire the Pi UI to the existing company-scoped `/api/draft-reply` workflow, including authenticated company selection, behind the default-off `PI_APP_LIVE_AI_ENABLED` operator flag.
- [x] Display returned approved knowledge-source excerpts and answer-quality review status, issues and warnings in the live draft preview.
- [ ] Owner approves provider spend, enables the flag only in isolated non-production, and completes a live end-to-end draft verification using synthetic company data.
- [ ] Add server-authoritative Pi payment lifecycle (create, approve, complete, cancel, incomplete-payment recovery).
- [x] Add unit tests for valid, invalid, oversized, malformed and upstream-failure Pi tokens, plus route checks proving identity verification does not grant workspace access.
- [x] Add PostgreSQL RLS and unit coverage for first-workspace authorization, duplicate membership rejection, tenant isolation and atomic audit creation.
- [ ] Complete owner-operated Pi Browser Sandbox end-to-end verification for the first-workspace and invitation paths.
- [ ] Add tests for payment idempotency if a Pi payment lifecycle is included in scope.
- [x] Add an initial prototype privacy notice; [ ] validate PiNet, complete legal privacy policy, listing requirements, demo video and submission assets.
- [ ] Owner registration in Pi Developer Web Console (must be done by the account owner).

## Pi Network compliance gates

Before any Mainnet listing/submission, verify the current official requirements:
- Pi SDK authentication only for Mainnet-listed app login.
- Transactions in Pi only.
- Professional, fully functional UI; no dead controls.
- Minimal data collection and a clear privacy policy.
- PiNet integration.
- App name, original logo, accurate English description and preview images.
- App must deliver utility inside the Pi ecosystem, not act merely as a funnel to an external service.

Pi docs:
- https://minepi.com/pi-next/
- https://developers.minepi.com/docs/authenticate-user/Authentication
- https://developers.minepi.com/docs/build-first-app/MainnetListing
- https://developers.minepi.com/docs

## Release checklist

A feature is not marked complete until it has automated tests and a manual end-to-end check in the Pi sandbox. A green CI run does not prove a live Pi identity/payment integration. The final reviewer must see exactly what works, what is simulated, and what remains blocked.
