# Pi Hackathon Demo — Operator Script

## Purpose

Demonstrate the isolated VANDAL Business Pi prototype honestly and safely. The Pioneer-facing code now uses Pi Authentication as its only sign-in method and exchanges the verified Pi identity for a short-lived first-party VANDAL session. This code path is not yet Mainnet-ready: the RSA session keys, isolated environment migration, Pi Browser Sandbox run, and PiNet integration must still be verified.

## Three-minute walkthrough

### 0:00–0:25 — Product context

Say:

> VANDAL is designed as a multilingual AI business employee, not just a chat window. It brings customer communication, company knowledge and business workflows into one controlled workspace. This prototype provides a Pi-only identity entry point while preserving VANDAL's own account and tenant security boundaries.

Show the public workspace preview in an ordinary browser first. Explain that visitors can explore the public interface through PiNet without signing in; protected company actions require **Sign in with Pi**; the standard-browser OAuth callback is available when the owner has configured it, and Pi Browser Sandbox remains the manual test path.

### 0:25–1:15 — Pi identity and access boundary

Only if the owner has configured the isolated RSA session keys and completed the Pi Browser Sandbox test:

1. Open the public preview through PiNet in a standard browser.
2. If the verified Pi Sign-in client ID and redirect URI are configured, select **Sign in with Pi** and show the redirect/callback flow; otherwise demonstrate the Pi Browser Sandbox SDK path.
3. Sign in with a synthetic Pi Sandbox identity.
4. Show that the server verifies the Pi Sign-in or Pi SDK access token through the fixed Pi Platform `/v2/me` endpoint.
5. Show the authenticated preview and explain that the backend resolves a stable VANDAL user from the verified Pi UID.
6. Show that no company membership, role or workspace is granted by Pi sign-in alone.
7. On the no-membership screen, explicitly create a synthetic first workspace. Show that the Pioneer becomes its initial owner only after pressing the create action; explain that the API serializes the operation and records the company, owner membership and audit event together.
8. Show the alternative path for an existing company: reveal the Pioneer’s own verified Pi UID, use the owner-only **Team & access** panel to create a one-time UID-bound invitation, and accept it with the intended Pi account. Explain that a different Pi UID cannot claim it.
9. Sign out and explain that the short-lived VANDAL token is revoked and held only in browser memory.

Say:

> Pi proves control of a Pi identity. VANDAL maps that verified identity to a minimal user account and keeps company access separate. An owner or admin must provision membership and role; authentication alone never grants access to company data.

If the keys, Pi Sign-in client ID/redirect URI or Pi Sandbox are not configured, show the UI/code path only and explicitly say that the corresponding live authentication path has not yet been verified. Do not simulate a successful live Pi login.

### 1:15–2:10 — Multilingual AI employee concept

1. Open **AI employee**.
2. Use the prefilled synthetic German complaint: a damaged item from order `#DEMO-2048`.
3. Press **Run local demo** to show the clearly labelled rules-based complaint triage: operator-review priority, missing evidence and order details, a safe internal checklist, a no-unverified-promises guardrail, and a multilingual reply draft. This is a local simulation; it does not inspect an order or company policy and is not live AI.
4. If (and only if) the owner has explicitly approved provider spend and enabled `PI_APP_LIVE_AI_ENABLED=true` on an isolated non-production environment, select the synthetic company and press **Generate live AI draft**. Otherwise keep live AI disabled.
5. Change the reply language and repeat using the same approved mode.
6. In live mode only, show the internal operator-decision control. An authorized owner/admin may record approve, request-more-information or reject against the saved decision run. Explain that this records an internal review decision only; it does not send the customer reply.

Say when live mode is disabled:

> The prototype includes a deterministic offline simulation with keyword rules and fixed multilingual templates in German, Polish, English, Turkish, Arabic and Ukrainian. Live AI is wired to the existing VANDAL tenant-authorized draft workflow but is disabled by default to prevent unapproved API spend. No request is made unless the operator enables the feature and the signed-in user explicitly presses Generate live AI draft.

Say when live mode has been separately approved and verified:

> VANDAL prepares a real multilingual draft using the selected company’s authorized profile, approved knowledge and memory. Existing tenant permissions, quality review, audit and retention controls apply. The preview displays returned approved knowledge-source excerpts and quality-review issues or warnings. The draft is saved for operator review; it is not sent automatically.

### 2:10–2:45 — Trust and operator control

Show **Company knowledge** and **Activity & approvals** as workspace previews. If live AI has been separately approved and verified, return to the generated draft and show the internal operator-decision control.

Say:

> The intended product separates company knowledge from conversation history and keeps consequential actions behind human review. These screens are previews; no customer reply is sent and no payment lifecycle is enabled in this prototype.

### 2:45–3:00 — Close

Say:

> VANDAL combines Pi-only sign-in with a multilingual business employee workflow. This prototype still needs verified Pi Browser Sandbox testing, PiNet integration, final privacy and listing assets, and an approved live business demonstration before submission.

## Implemented controls to describe

- Pi access tokens are verified server-side against the fixed Pi Platform identity endpoint.
- Pi UID is derived from the verified provider response, not trusted from browser input.
- The Pi workspace offers no Auth0 or email login; Pi Authentication is the only Pioneer-facing sign-in method for protected actions. Standard-browser Pi Sign-in uses a registered HTTPS callback and state validation; the Pi Browser Sandbox flow remains available for testing.
- A public preview is available without Pi authentication so PiNet visitors can inspect the app before opening Pi Browser for protected interactions.
- First Pi sign-in resolves a stable VANDAL user identity but creates no company membership, role or workspace access. A separate, explicit Pi-only first-workspace action can create one company and its initial owner membership atomically; existing companies continue to use UID-bound invitations.
- First-party VANDAL sessions use a dedicated RS256 key pair, exact issuer/audience, key ID, token-use claim, 10-minute expiry and unique JTI.
- The verifier checks the configured public key and shared token-revocation store; failures fail closed.
- The browser retains the short-lived VANDAL token in memory only; it does not persist the raw Pi provider access token.
- PostgreSQL RLS allows a Pi user row to be provisioned only for the server-verified Pi issuer/subject.
- The local demo handler has no network or browser-storage access.

## Do not claim

- Do not call the local demo a live AI/LLM integration.
- Do not claim live Pi Browser/Sandbox success until it has actually been tested in Pi Browser.
- Do not claim that Pi authentication grants company/workspace access.
- Do not claim that the prototype sends customer replies, processes payments, or reads real orders/invoices.
- Do not describe the preview screens as connected production features.
- Do not claim PiNet integration until it is configured and verified.

## Pre-demo checklist

- [ ] Confirm the exact branch and commit being demonstrated.
- [ ] Confirm latest CI run for that commit is green.
- [ ] Configure the isolated RSA session keys without committing or sharing them.
- [ ] Verify Pi-only authentication and complete the PiNet Developer Portal subdomain registration after the app is listed in the Ecosystem App.
- [ ] Complete the live flow in Pi Browser/Sandbox using synthetic accounts only.
- [ ] Confirm first login creates no company membership or role and repeat login resolves the same VANDAL user.
- [ ] Confirm the explicit first-workspace action creates one company, one owner membership and one audit event, and that repeat attempts are rejected.
- [ ] Run the local demo and show the explicit simulation label.
- [ ] Do not use production customer data or production credentials.
- [ ] Do not merge or deploy this branch as part of the demo.
