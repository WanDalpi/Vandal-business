# VANDAL Business Workspace — Pi prototype

This is an isolated Pi Network entry point for the VANDAL Business hackathon workstream.

**Current state:** Pi token verification, authenticated VANDAL-to-Pi account linking, and privacy-safe success/failure audit events are implemented on the isolated hackathon branch. The first OIDC/Pi UI flow is implemented, but the Auth0 callback URL and live Pi Sandbox flow still need owner-side configuration and verification. The AI employee panel includes a deterministic, browser-only synthetic demo; it is not a live LLM integration. This is not a production release.

## Run locally

From the repository root, install the normal project dependencies and configure the existing VANDAL test/development environment. Then run:

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/pi-app/`.

The Pi SDK is initialized in Sandbox mode. Pi authentication must be completed inside a supported Pi Browser/Sandbox environment. The backend verifies the SDK access token with the fixed Pi Platform endpoint:

`GET https://api.minepi.com/v2/me`

## Auth0 configuration for the Pi UI

Before testing the browser flow on a deployed staging origin, add these exact origin-based entries to the existing Auth0 Single Page Application:

- **Allowed Callback URLs:** `https://<staging-host>/pi-app/`
- **Allowed Logout URLs:** `https://<staging-host>/pi-app/`
- **Allowed Web Origins:** `https://<staging-host>`

The application uses the existing public client ID and API audience returned by `/api/public-config`. The SPA SDK uses in-memory token caching; never add a client secret to the browser or repository. These dashboard settings are owner-managed and are not changed by this branch.

## Backend endpoints

### Verify a Pi identity

`POST /api/pi/auth/verify`

Request body:

```json
{"accessToken":"<short-lived Pi SDK access token>"}
```

The token is sent only to the backend for verification. It is not written to local storage, logged, or persisted. The response confirms only the Pi identity; it does not create a VANDAL session or grant workspace access.

### Link Pi to an existing VANDAL account

The MVP exposes:

- `GET /api/pi/auth/link-status` — lets the signed-in user restore the linked/unlinked UI state without exposing another user's identity.

- `POST /api/pi/auth/link-intent` — requires the existing authenticated VANDAL user and creates a short-lived, single-use intent.
- `POST /api/pi/auth/link` — requires the same authenticated VANDAL user, the intent, a fresh Pi access token, and explicit `confirm=true`.

The backend derives the Pi UID only from its verified Pi Platform response. The intent is stored hashed and consumed once. The endpoint does not create a VANDAL user, application session, company, membership, or role. A successful response explicitly reports `workspace_access=false`.

## Explicit current limitations

- The first Auth0 OIDC login and explicit Pi-link confirmation flow is wired into the Pi UI. Live use still requires adding the deployed `/pi-app/` URL to Auth0 Allowed Callback URLs and verifying the flow in Pi Sandbox.
- A verified or linked Pi identity does **not** create a VANDAL account, app session, company, membership, role, or workspace permission.
- No company data is accessible from the Pi prototype.
- Successful Pi linking writes an append-only audit event atomically with the link. Rejected linking attempts write minimal, privacy-safe failure audit records on a best-effort basis; they do not store raw tokens, Pi UIDs, or intent values.
- The AI draft form always includes a deterministic local simulation using keyword rules and fixed multilingual templates; it does not call OpenAI, access business records, or send messages.
- An optional live AI draft path is available only when the operator explicitly sets `PI_APP_LIVE_AI_ENABLED=true` in the non-production environment. It uses the existing `/api/draft-reply` endpoint, requires an active company membership, and relies on the existing tenant authorization, company knowledge, memory, decision review, audit, and conversation-retention controls. The button makes no request while the flag is false. A live request can incur provider charges, so keep the flag false until the owner separately approves usage and spending limits. Live drafts remain unsent and require human review.
- No Pi payment flow is implemented and no real payment can be made.
- The Pi developer-console app registration and Sandbox URL must be configured by the account owner. Mainnet setup is not part of this prototype.
- Do not use production customer data or production credentials in this prototype.

## Security notes

- The Platform API URL is a fixed constant; user input cannot choose the verification host.
- The Pi access token is sent as a Bearer token over HTTPS to Pi's `/me` endpoint.
- Invalid tokens are rejected. Pi API timeouts and upstream failures fail closed.
- The endpoints do not trust client-supplied UID/username or authorization fields.
- Account linking requires an existing VANDAL-authenticated user and explicit confirmation.
- The Pi identity table uses forced row-level security and uniqueness constraints.
- The Pi UI is mounted separately at `/pi-app`; existing Auth0 routes and OIDC configuration are unchanged.
- All work remains on `hackathon/pi-next-vandal-business`; no merge, staging deploy, or production deploy is authorized.

See [the account-linking security design](../docs/PI_ACCOUNT_LINKING_SECURITY_DESIGN.md) for implemented controls, pending gates, and the jury-readiness checklist.

Official references:
- https://developers.minepi.com/docs/authenticate-user/Authentication
- https://developers.minepi.com/docs/api-reference/Platform
- https://developers.minepi.com/docs/api-reference/SdkReference


## Local synthetic AI demo

The **Run local demo** action remains a deterministic browser-only simulation: it uses keyword rules and fixed multilingual templates, makes no network request, and does not access company or customer records. The separate **Generate live AI draft** action is an opt-in path to the existing tenant-authorized VANDAL draft endpoint. It stays disabled unless the operator explicitly enables `PI_APP_LIVE_AI_ENABLED`; a signed-in user must also select an active company and press the button. Live results display approved knowledge-source excerpts and the answer-quality review, remain unsent, and require human approval. Do not enable the flag or make provider calls until the owner separately approves spend and completes synthetic-data verification.
