# Pi Sandbox — Manual Owner Verification

This checklist is an owner-operated verification gate for the isolated hackathon prototype. It does not authorize a staging deployment, production deployment, main-branch change, or Pi Developer Console change by an automated agent.

## Safety preflight

- [ ] Confirm the app is running only on an explicitly approved non-production origin.
- [ ] Confirm the page shows `PI SANDBOX`, not a Mainnet environment.
- [ ] Use synthetic Pi identities only.
- [ ] Confirm the dedicated `PI_SESSION_PRIVATE_KEY`, `PI_SESSION_PUBLIC_KEY` and `PI_SESSION_KEY_ID` are configured only in the isolated test service; never share their values.
- [ ] Do not paste access tokens, private keys, or raw Pi UID values into chat, screenshots, issue comments, or logs.
- [ ] Confirm the current branch and commit are `hackathon/pi-next-vandal-business` and the latest CI run for that commit is green.

## Browser flow

1. Before enabling Pi Sign-in, set the exact public validation value supplied by Pi Developer Portal as `PI_DOMAIN_VALIDATION_KEY`; verify `GET /validation-key.txt` returns that value as plain text and returns 404 when unset. Do not include it in screenshots or logs.
2. Open the PiNet URL in an ordinary browser (after the app has been listed and its PiNet subdomain registered).
   - If Pi Sign-in is configured, test the standard-browser redirect to Pi, callback state validation, immediate removal of the URL fragment and successful server-side identity verification.
   - Repeat with a deliberately incorrect state and verify that no VANDAL session is created.
   - Expected: the public workspace preview is visible without Pi authentication or Pi SDK access.
   - Expected: Pi authentication is not invoked automatically. If the Pi SDK is unavailable, the sign-in control stays disabled; otherwise authentication starts only after an explicit click. The local-only demo preview remains available.
   - Expected: no company data, live AI request, or protected action is available without a valid VANDAL session.
3. Open `/pi-app/` in Pi Browser with the configured Sandbox app.
   - Expected: the Pioneer-facing app displays Pi as its only sign-in method; no Auth0 or email/password login is offered or loaded.
4. Press **Sign in with Pi** and complete Pi Sandbox authentication.
   - Expected: the browser sends the Pi SDK access token to `POST /api/pi/auth/session`.
   - Expected: the backend verifies the token through the fixed Pi Platform `/v2/me` endpoint before creating or resolving a VANDAL user.
   - Expected: the browser retains only the short-lived VANDAL session in memory; the raw Pi access token is not persisted.
   - Expected: the app shows the authenticated Pi identity and states that company access is assigned separately.
5. Refresh the page.
   - Expected: the in-memory VANDAL session is gone and the app requires Pi authentication again; no localStorage/sessionStorage token remains.
6. Sign in again with the same synthetic Pi identity.
   - Expected: the same VANDAL user row is resolved from the verified Pi UID; a duplicate user is not created.
7. Sign in with a second synthetic Pi identity.
   - Expected: a different VANDAL user row is resolved; neither identity inherits the other's account.
8. Confirm first-time Pi sign-in creates no company, membership, role, or workspace data.
   - Expected: the company list is empty and the first-workspace form is shown as a separate explicit action.
9. Create a synthetic first workspace using the form.
   - Expected: the API derives the user from the verified Pi session, creates exactly one company, assigns the caller the initial `owner` membership, and records a `company.created` audit event atomically.
   - Expected: a repeated request or a second workspace attempt is rejected; no caller-supplied UID, user ID, role or company ID is accepted.
10. Sign in with a second synthetic Pi identity and verify it has no access to the first user's company. If testing an existing company, have its owner create a UID-bound invitation and accept it with the matching Pi account.
11. Try an invitation with a different Pi account, replay the token, and verify both are rejected.
12. With an explicitly authorized synthetic company membership, test company selection and the tenant-authorized draft workflow.
   - Expected: company access is limited to the explicit membership and role; cross-tenant access is rejected.
13. From the signed-in Pi session, call `GET /api/pi/auth/me` and verify it returns only that account's own Pi UID.
14. Sign out.
   - Expected: the current VANDAL session is revoked through the shared revocation store and the browser clears its in-memory token.

## Recovery and failure checks

- [ ] Missing, malformed or mismatched RSA keys cause Pi session exchange to fail closed with HTTP 503; no user row is created.
- [ ] Invalid or expired Pi access tokens are rejected by the Pi Platform verifier.
- [ ] Invalid signature, unexpected key ID, issuer, audience, token type or token-use claim is rejected.
- [ ] Redis/revocation-store outage fails closed; no fallback to an unverified session is allowed.
- [ ] A disabled VANDAL user cannot obtain a new Pi session.
- [ ] If Pi Sandbox is unavailable, the UI must not claim authentication succeeded.
- [ ] If a test fails, record only the test name, timestamp, non-production environment, and safe error code. Never include tokens, keys, or raw provider identifiers.

## Automated coverage

CI covers migration upgrade/downgrade, PostgreSQL integration tests, isolated backup/restore, Pi Platform token verification, dedicated RS256 session signing and verification, key mismatch rejection, Pi identity first-login provisioning without company membership, and UI assertions for Pi-only login. A green CI run does not replace the manual Pi Browser Sandbox test.

## Stop conditions

Stop the manual run and do not retry repeatedly if:
- a Pi identity resolves to the wrong VANDAL user;
- any company/workspace data becomes visible from Pi authentication alone;
- a raw access token or secret appears in browser or server logs;
- a user-controlled issuer, subject, redirect or verification URL is accepted;
- the app is not clearly running in Sandbox/non-production mode.

## Evidence to retain

Record only:
- branch and commit SHA;
- Pi Sandbox environment label;
- pass/fail for each numbered step;
- safe HTTP status/error code where relevant;
- whether a first-login user has zero company memberships.

Do not retain raw access tokens, private keys, Pi UIDs, or customer data.
