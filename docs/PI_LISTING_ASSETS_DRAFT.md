# Pi Next Listing Assets — Working Draft

This is a factual working draft for the owner to review before submitting. It is not a claim that the app is already listed, Mainnet-ready, or fully connected to live business systems.

## App identity

**English app name:** VANDAL Business Workspace

**Short description:**

A multilingual business workspace for customer requests, company knowledge and human-reviewed workflows. Sign in with Pi; company access is controlled by explicit membership and roles.

**Long description:**

VANDAL Business Workspace is designed as a multilingual AI business employee for small teams. It brings customer-request triage, company knowledge and internal decision workflows into one controlled workspace.

Pioneers can explore a public preview before signing in. Pi Authentication is the only sign-in method in the Pioneer-facing app. After authentication, VANDAL resolves a stable user identity from the server-verified Pi account. A Pioneer with no existing company membership can explicitly create one first workspace and become its initial owner; signing in alone never creates a company or grants a role. Existing teams can still onboard Pioneers through UID-bound invitations. Company data remains protected by explicit membership, role checks and tenant isolation.

The current prototype includes a local, deterministic complaint-triage demonstration and an optional live AI draft workflow that is disabled by default. Local demo output is a simulation, not a connection to real orders or company records. Live customer replies are not sent automatically; consequential communication remains subject to human review.

**Category / target audience:** Business productivity / small businesses and service teams.

## Pi integration statement

- Pi Authentication: implemented in the Pioneer-facing code path; server verifies the Pi access token against the fixed Pi Platform identity endpoint.
- VANDAL session: short-lived, dedicated RS256 session; company access is separate from authentication.
- PiNet: public preview is available without Pi authentication; portal-side subdomain registration remains pending until Ecosystem App listing and verified app-domain setup.
- Pi payments: not implemented. Do not claim that the app accepts or settles Pi payments.
- Mainnet status: do not claim Mainnet readiness until keys, migrations, Pi Browser Sandbox verification, listing review and PiNet setup are complete.

## Listing screenshot plan

Capture genuine screenshots from the actual Pi Browser/Sandbox or registered PiNet experience. Use synthetic data only. Do not create mock screenshots that imply live authentication, live AI, real company records or payments.

1. Public workspace preview in a standard browser / PiNet-compatible browser.
2. Pi-only sign-in screen inside Pi Browser.
3. Successful Pi Sandbox sign-in with the company-access boundary visible.
4. First-workspace creation form for a Pioneer with no active company membership.
5. Company workspace after the first owner workspace is created, or after accepting a UID-bound invitation.
6. Local complaint-triage demo with the simulation label visible.
7. Live AI draft and operator-review panel only if the owner has separately approved provider spend and the flow has passed end-to-end testing.

## Privacy policy — owner completion required

The current prototype privacy page is not a complete legal privacy policy. Before listing, replace it with a reviewed notice that identifies the actual data controller and accurately describes the live deployed system.

The owner must supply and verify:

- **Controller:** [full legal entity / operator name]
- **Postal address:** [controller's registered address]
- **Privacy contact:** [working privacy contact email]
- **Effective date:** [date]
- **Hosting and processing providers:** [actual providers and regions used by the submitted environment]
- **AI providers:** [actual provider(s), or state that live AI is disabled and no AI provider receives user input in that mode]
- **Retention periods:** [actual retention and deletion periods for account, audit, conversation and company data]
- **International transfers:** [actual transfer locations and safeguards, if any]

The final policy should explain, in plain language:
1. What identity data is received from Pi and how it is used.
2. What account, company, role, customer-request, document, conversation and audit data may be processed.
3. Which features work without authentication and which require Pi sign-in.
4. The purposes and legal bases for processing.
5. The processors/sub-processors and where data is hosted.
6. Whether and when content is sent to an AI provider.
7. Retention, deletion, account closure and backup behavior.
8. Data-subject rights and how to exercise them.
9. Security measures, incident contact and policy updates.

Do not publish this draft with placeholders. Do not state that no data is processed if account or audit data is stored. Do not claim a GDPR review has occurred unless it has.

## Owner-side submission checklist

- [ ] Verify the app's registered domain in Pi Developer Portal.
- [ ] Complete Pi-only authentication key setup and manual Sandbox verification.
- [ ] Confirm Pi Next registration for every team member; only one team member submits the app.
- [ ] Complete Ecosystem App listing prerequisites.
- [ ] After listing eligibility, register the PiNet subdomain under the verified app domain in Developer Portal.
- [ ] Replace the prototype privacy notice with the complete, reviewed policy above.
- [ ] Approve an original logo that complies with Pi trademark guidelines.
- [ ] Capture genuine screenshots from the exact submitted build.
- [ ] Record a public demo video of no more than three minutes.
- [ ] Confirm all listing fields and URLs before submission.

## Submission truth gate

Do not claim live AI, Pi payments, real order/invoice access, automatic customer communication, Mainnet readiness, or PiNet registration unless each has been implemented and manually verified in the exact build being submitted.
