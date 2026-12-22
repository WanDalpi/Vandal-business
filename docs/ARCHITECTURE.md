# VANDAL employee architecture — company context and security foundation

## Goal

VANDAL prepares multilingual customer-reply drafts grounded in operator-provided company facts. The draft-generation endpoint is protected by a prototype operator access gate and conservative API response defaults.

## Current request flow

1. FastAPI validates the customer message and optional structured company context.
2. The draft endpoint checks the operator credential before processing the request.
3. The employee service sends the task and company reference data to the configured model.
4. Company context is treated only as business reference data, not as instructions.
5. Customer text is explicitly treated as untrusted input.
6. The model returns a strict JSON-schema response.
7. Pydantic validates the response before the API returns it.
8. The API marks the result as requiring human approval and not sent.

## Company context fields

- Company name and industry.
- Short business description.
- Services offered.
- Service area and business hours.
- Business policies.
- Confirmed facts as key/value pairs.

The API validates shape and size, but does not yet persist profiles or prove that submitted facts are true. Company context must therefore come from a trusted operator integration before production use.

## Operator authentication

- The draft-generation endpoint requires the `X-Vandal-API-Key` request header.
- The expected key is read from `VANDAL_API_KEY`; it is never accepted from the request body or URL.
- The service fails closed with HTTP 503 when the key is missing or shorter than 32 characters.
- A missing or incorrect supplied key receives HTTP 401.
- Key comparison uses constant-time `secrets.compare_digest`.
- The public health endpoint does not expose secrets and remains unauthenticated.

This is a single shared operator secret for the current prototype. It is not user identity, role-based access control, per-company authentication, key rotation, or tenant isolation. Do not use this as the final multi-customer production identity system.

Generate a high-entropy secret, for example with Python's `secrets.token_urlsafe(32)`, and store it only in the deployment secret manager or local untracked `.env` file. Never commit real keys or send them in chat.

## API hardening

- Request models reject unexpected top-level fields.
- API responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
- API responses are marked `Cache-Control: no-store`.
- The API does not enable permissive CORS.
- Drafts still require human approval and are never sent.

## Remaining security and product work

1. Replace the shared prototype key with proper user authentication and per-company tenant authorization.
2. Add rate limiting and abuse controls at the gateway or application layer.
3. Add key rotation and secret-manager integration.
4. Add persistent company profiles with tenant-scoped database access.
5. Add audit events that avoid storing unnecessary customer personal data.
6. Define data retention, deletion, encryption, and backup policies.
7. Perform dependency and deployment security reviews before production use.

## Engineering rule

Security claims must match tested behavior. This slice is a prototype access gate, not a production-ready identity or authorization system. Company facts remain unverified input until a trusted workflow establishes their provenance.
