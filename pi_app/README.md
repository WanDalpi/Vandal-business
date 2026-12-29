# VANDAL Business Workspace — Pi prototype

This is an isolated Pi Network entry point for the VANDAL Business hackathon workstream.

## Run locally

From the repository root, install the normal project dependencies and configure the existing VANDAL test/development environment. Then run:

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/pi-app/`.

The Pi SDK is initialized in Sandbox mode. Pi authentication must be completed inside a supported Pi Browser/Sandbox environment. The backend verifies the SDK access token with the fixed Pi Platform endpoint:

`GET https://api.minepi.com/v2/me`

The verification endpoint is:

`POST /api/pi/auth/verify`

Request body:

```json
{"accessToken":"<short-lived Pi SDK access token>"}
```

The token is sent only to the backend for verification. It is not written to local storage, logged, or persisted. The response confirms only the Pi identity.

## Explicit current limitations

- A verified Pi identity does **not** create a VANDAL account, app session, company, or membership.
- No company data is accessible from the Pi prototype.
- The AI draft form is a non-functional preview; it does not call OpenAI or send messages.
- No Pi payment flow is implemented and no real payment can be made.
- The Pi developer-console app registration, Sandbox URL, and Mainnet setup must be completed by the account owner.
- Do not use production customer data or production credentials in this prototype.

## Security notes

- The Platform API URL is a fixed constant; user input cannot choose the verification host.
- The Pi access token is sent as a Bearer token over HTTPS to Pi's `/me` endpoint.
- Invalid tokens are rejected. Pi API timeouts and upstream failures fail closed.
- The endpoint does not trust client-supplied UID/username and returns no company authorization.
- The Pi UI is mounted separately at `/pi-app`; existing Auth0 routes and OIDC configuration are unchanged.

Official references:
- https://developers.minepi.com/docs/authenticate-user/Authentication
- https://developers.minepi.com/docs/api-reference/Platform
- https://developers.minepi.com/docs/api-reference/SdkReference
