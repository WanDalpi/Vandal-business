# Pi Sandbox — Manual Owner Verification

This checklist is an owner-operated verification gate for the isolated hackathon prototype. It does not authorize a staging deployment, production deployment, main-branch change, or Auth0/Pi console change by an automated agent.

## Safety preflight

- [ ] Confirm the app is running only on an explicitly approved non-production origin.
- [ ] Confirm the page shows `PI SANDBOX`, not a mainnet environment.
- [ ] Use synthetic VANDAL and Pi test identities only.
- [ ] Confirm the Auth0 SPA has the exact non-production `/pi-app/` callback and logout URLs and the origin in Allowed Web Origins.
- [ ] Do not paste access tokens, client secrets, API keys, or raw Pi UID values into chat, screenshots, issue comments, or logs.
- [ ] Confirm the current branch and commit are `hackathon/pi-next-vandal-business` and the latest CI run for that commit is green.

## Browser flow

1. Open `/pi-app/` in Pi Browser with the configured Sandbox app.
2. Sign in with an existing synthetic VANDAL account.
   - Expected: VANDAL sign-in succeeds independently of Pi SDK availability.
   - Expected: no VANDAL account or workspace is created by Pi authentication.
3. Press **Continue with Pi** and complete Pi Sandbox authentication.
   - Expected: the server verifies the Pi token through the fixed Pi Platform `/v2/me` endpoint.
   - Expected: the page displays the verified Pi username (or a generic verified identity label).
   - Expected: the page explicitly says nothing is linked until confirmation.
4. Press **Cancel**.
   - Expected: the confirmation card closes and the identity remains unlinked.
5. Repeat Pi authentication and press **Confirm and link**.
   - Expected: the server creates a short-lived, single-use intent and links the verified Pi UID to the currently authenticated VANDAL user.
   - Expected: the response explicitly reports `workspace_access=false`.
   - Expected: the UI shows an identity-linked preview, not company data.
6. Reload the page while signed in.
   - Expected: the link status is restored for that same VANDAL account.
   - Expected: the page still states that workspace access is not provisioned.
7. Sign out and sign in with a second synthetic VANDAL account.
   - Expected: the second account does not inherit the first account's Pi link.
   - Expected: attempting to link the already-linked Pi identity is rejected with a generic conflict.
8. Sign back into the original synthetic VANDAL account.
   - Expected: the original linked state is restored.

## Recovery and failure checks

- [ ] If the link request response is interrupted after the server commits, reload or retry and confirm the UI reconciles using the authenticated `link-status` endpoint rather than creating a duplicate link.
- [ ] If Pi Sandbox is unavailable, confirm VANDAL sign-in remains available and the page does not claim Pi verification succeeded.
- [ ] If Auth0 callback configuration is wrong, stop; do not work around it by weakening callback validation or adding wildcard origins.
- [ ] If Redis/API protection is unavailable, expect a fail-closed error (503), not a silent fallback.
- [ ] If a test fails, record only the test name, timestamp, non-production environment, and safe error code. Never include tokens, secrets, or raw provider identifiers.

## Automated coverage already expected

The branch CI covers migration upgrade/downgrade, PostgreSQL integration tests, isolated backup/restore, token verification behavior, explicit confirmation, replay rejection, expired intents, cross-user intent rejection, duplicate Pi identity rejection, privacy-safe audit behavior, and dedicated Pi endpoint rate limits.

## Stop conditions

Stop the manual run and do not retry repeatedly if:
- a linked identity appears under the wrong VANDAL account;
- any company/workspace data becomes visible from Pi linking alone;
- a raw access token or secret appears in browser or server logs;
- a callback or origin mismatch would require wildcard configuration;
- the app is not clearly running in Sandbox/non-production mode.

## Evidence to retain

Record only:
- branch and commit SHA;
- Auth0/Pi environment labels (not credentials);
- pass/fail for each numbered step;
- safe HTTP status/error code where relevant;
- whether the final UI still states `workspace_access=false`.

Do not retain raw access tokens, intent values, Pi UIDs, or customer data.
