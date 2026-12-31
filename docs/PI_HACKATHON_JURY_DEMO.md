# Pi Hackathon Demo — Operator Script

## Purpose

Demonstrate the isolated VANDAL Business Pi prototype honestly and safely. This script distinguishes implemented identity/security flows from the local synthetic AI preview. It is not a production-readiness claim. **Important:** the current two-step Auth0 + Pi-link prototype is not yet compliant with Pi Mainnet Listing Requirements, which specify Pi Authentication only. Do not present this prototype as Mainnet-ready until Pi-only Pioneer sign-in and PiNet integration have been implemented and verified.

## Three-minute walkthrough

### 0:00–0:25 — Product context

Say:

> VANDAL is designed as a multilingual AI business employee, not just a chat window. It brings customer communication, company knowledge and business workflows into one controlled workspace. This prototype explores a Pi identity entry point while preserving VANDAL's own account and tenant security boundaries.

Show the welcome screen and the two-step sign-in sequence.

### 0:25–1:15 — Identity boundary

Until the Pi-only sign-in migration is complete, this is a development-only identity-boundary demonstration, not the final Mainnet sign-in flow. If the current Auth0 callback and Pi Sandbox have been configured and live-tested by the owner:

1. Sign in with an existing VANDAL account.
2. Authenticate with Pi inside Pi Browser/Sandbox.
3. Show the server-verified Pi identity.
4. Explain that no account link occurs until the user presses **Confirm and link**.
5. Show the linked state.

Say:

> Pi proves control of a Pi identity. VANDAL still authenticates the business user. Linking does not create a VANDAL user, company membership, role, session or workspace permission.

If live Pi setup is not available, show the UI flow and explain that the callback/Sandbox integration remains an owner-side verification gate. Do not simulate a successful live Pi authentication.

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

> The intended product separates company knowledge from conversation history and keeps consequential actions behind human review. These screens are previews; no company workspace or live action integration is connected in this Pi prototype.

### 2:45–3:00 — Close

Say:

> The prototype demonstrates an early Pi identity-linking security boundary and the direction of a multilingual business employee. It is not Mainnet-listing-ready yet. The next gates are Pi-only app authentication, PiNet integration, live Pi Sandbox verification, and a separately approved integration of real AI and business systems.

## Implemented controls to describe

- Pi access tokens are verified server-side against the fixed Pi Platform identity endpoint.
- Pi UID is derived from the verified provider response, not trusted from browser input.
- Linking requires an existing authenticated VANDAL identity and explicit user confirmation.
- Link intents are short-lived, single-use and stored as hashes.
- Database uniqueness constraints and forced row-level security protect identity links.
- Successful link audit is committed atomically with the link.
- Failed link attempts record minimal reason codes on a best-effort basis; raw tokens, Pi UIDs and intent values are not stored in audit details.
- Browser OIDC token cache is memory-only.
- The local demo handler has no network or browser-storage access.

## Do not claim

- Do not call the local demo a live AI/LLM integration.
- Do not claim live Pi Browser/Sandbox success until it has actually been tested in Pi Browser.
- Do not claim that Pi linking grants company/workspace access.
- Do not claim that the prototype sends customer replies, processes payments, or reads real orders/invoices.
- Do not describe the preview screens as connected production features.

## Pre-demo checklist

- [ ] Confirm the exact branch and commit being demonstrated.
- [ ] Confirm latest CI run for that commit is green.
- [ ] Do not claim Mainnet readiness while the app still requires Auth0 as a Pioneer login.
- [ ] Verify Pi-only authentication and PiNet integration before recording the final submission demo.
- [ ] Complete the live flow in Pi Browser/Sandbox using synthetic accounts only.
- [ ] Confirm the Pi link state survives refresh and remains scoped to the signed-in VANDAL account.
- [ ] Run the local demo and show the explicit simulation label.
- [ ] Do not use production customer data or production credentials.
- [ ] Do not merge or deploy this branch as part of the demo.
