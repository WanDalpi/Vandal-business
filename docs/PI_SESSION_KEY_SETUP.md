# Pi-only VANDAL session key setup

The Pi Pioneer login exchanges a server-verified Pi identity for a short-lived first-party VANDAL session. The session uses a dedicated RSA key pair; do not reuse Auth0 signing material.

## Generate a key pair locally

Run in a trusted local shell on the non-production operator device:

```sh
umask 077
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out pi-session-private.pem
openssl pkey -in pi-session-private.pem -pubout -out pi-session-public.pem
```

The private key file must remain private. Do not commit either key, paste either key into chat, or include them in screenshots, CI logs, issue comments, or application source.

## Configure the isolated test environment

Add these environment variables as secrets on the isolated Pi test service only:

- `PI_SESSION_PRIVATE_KEY`: complete contents of `pi-session-private.pem`.
- `PI_SESSION_PUBLIC_KEY`: complete contents of `pi-session-public.pem`.
- `PI_SESSION_KEY_ID`: a non-secret identifier such as `pi-session-staging-2026-12`.

Preserve the PEM header/footer and line breaks. If the hosting dashboard requires escaped newlines, use literal `\n` between PEM lines; the application normalizes them.

The service validates that both keys are RSA and that the public key matches the private key. It fails closed with HTTP 503 if either key is missing, malformed, or mismatched.

## Operational behavior

- Access tokens are RS256-signed, use a dedicated issuer and API audience, and expire after 10 minutes.
- The verifier requires the configured key ID, exact issuer/audience, `token_use=pi_session`, subject, VANDAL user ID, `iat`, `nbf`, `exp`, and unique `jti`.
- Every authenticated request checks the shared token-revocation store. Revocation-store failure fails closed.
- The Pi session is held in browser memory only. The raw Pi access token is exchanged and not retained by the UI.
- The database user is resolved from the verified Pi issuer/UID. No company membership or role is created during sign-in.

## Rotation

For a planned rotation, generate a new pair and new key ID, update the private/public key values together in the isolated service, and verify a fresh login plus rejection of tokens signed by the previous key. Because the verifier pins one active key, changing the key pair immediately invalidates sessions signed by the old key. Keep the 10-minute maximum token lifetime in mind.

Do not configure these values on production or enable a production deployment as part of this hackathon work. No production key generation, deployment, or secret change is authorized by this document.
