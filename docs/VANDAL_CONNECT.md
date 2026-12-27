# VANDAL CONNECT — integration platform architecture

**Status:** architecture decision / implementation plan. This document does not claim that provider integrations are implemented or enabled.

## Product principle

The customer sees one simple action: **Connect**. They authenticate with the provider, review the requested permissions on the provider's own consent screen, and return to VANDAL with a clear connected/disconnected status. VANDAL owns the complexity: authorization, token lifecycle, provider APIs, synchronization, error handling, audit and tenant isolation.

The interface must never ask customers to paste API keys, passwords, refresh tokens or mailbox credentials.

## Two different kinds of OAuth

Do not conflate these flows:

1. **Sign in to VANDAL** establishes the human's identity (the existing OIDC/Auth0 flow). Google or Microsoft may be offered as identity-provider buttons through the configured IdP. Sign in with Apple is an identity option only; it does not grant access to iCloud Mail, Drive-like files or a company's business data.
2. **Connect a business application** grants VANDAL delegated access to a company's Google Workspace, Microsoft 365 or another provider. This is a separate OAuth grant, separate client registration, separate scopes, separate token lifecycle and separate revocation path. A VANDAL login token must never be reused as a Google/Microsoft API token.

## Initial provider scope

Build a provider-neutral connection framework, then ship the first useful connectors:

| Release | Provider | Initial capabilities | Notes |
| --- | --- | --- | --- |
| 1 | Google Workspace | Gmail read/search, Drive file search/read metadata, Calendar read/create after explicit approval | Separate least-privilege scopes; Google app verification may be required for sensitive/restricted scopes. |
| 1 | Microsoft 365 / Graph | Outlook mail read/search, OneDrive/SharePoint file search/read metadata, Calendar read/create after explicit approval | Use delegated permissions first; avoid tenant-wide application permissions for MVP. |
| 2 | Slack | Search/read messages and channel context | Bot/user scopes must be explicit. |
| 2 | Dropbox | File search/read metadata | Keep content ingestion bounded and tenant-scoped. |
| Later | CRM and industry systems | Contacts, tickets, orders, work orders | Select based on pilot-customer demand. |
| Identity option | Sign in with Apple | VANDAL account authentication only | Not a general Apple business-data connector. |

Do not promise every product/API operation simply because a provider is listed. Each capability must be implemented, tested and separately enabled.

## User experience

1. Company owner/admin opens **Settings → Connected apps**.
2. Chooses Google Workspace or Microsoft 365 and presses **Connect**.
3. VANDAL creates a short-lived, single-use authorization transaction and redirects to the provider.
4. The provider shows its own consent page and requested scopes.
5. The callback validates the transaction, issuer, state, PKCE and provider response; tokens are stored securely.
6. VANDAL shows the provider, connected account/tenant label, granted capabilities, last successful check and **Disconnect**.
7. Users can ask VANDAL to use a connected source. Any write/send action requires an explicit confirmation step.

Never imply that clicking Connect grants all access. Show exactly what VANDAL can and cannot do.

## Backend boundaries

Introduce a provider-neutral integration layer rather than provider-specific logic inside the employee/draft endpoint.

- **Integration registry:** provider key, display name, supported capabilities, configuration/availability state.
- **Connection service:** start OAuth, validate callback, refresh tokens, check status, disconnect and revoke.
- **Provider adapters:** isolated Google, Microsoft and later provider API clients.
- **Capability layer:** narrow operations such as `mail.search`, `mail.get_message`, `files.search`, `files.get_metadata`, `calendar.list_events`, `calendar.create_event`.
- **AI tool gateway:** exposes only approved capability schemas to the decision engine; the model never receives raw access/refresh tokens and cannot invent arbitrary URLs, scopes or API calls.
- **Audit:** record actor, company, provider, capability, outcome and timestamps; never record tokens, authorization codes, message bodies or file contents in audit metadata.

Provider adapters must use fixed provider base URLs and allowlisted redirect/callback URLs. Do not build a generic arbitrary-URL fetch tool.

## Data and tenant isolation

Every connection belongs to exactly one company and records who authorized it. A connection is not shared across companies even if the same human belongs to multiple companies.

The future database model should include:

- `integration_connections`: UUID, company_id, provider, provider_account_id/tenant_id, display label, status, granted scopes, authorized_by_user_id, timestamps and last_error_code.
- `integration_credentials`: encrypted access/refresh token material, key version, expiry and rotation metadata. Keep credentials separate from ordinary connection metadata and inaccessible to normal list/read endpoints.
- `integration_oauth_transactions`: hashed state, PKCE verifier (short-lived), provider, company, initiating user, expiry and one-time-consumed timestamp.
- `integration_sync_cursors` only when a connector needs incremental sync; never store full provider content by default.

All company-owned rows require forced PostgreSQL RLS and company-scoped foreign keys where practical. The runtime role must remain a restricted non-owner role with NOBYPASSRLS. Enforce owner/admin permission to connect or disconnect company-wide integrations. Employee access to connected data must be separately authorized by company policy and connector capability.

## Credential protection — release blocker

- Encrypt tokens at rest with authenticated envelope encryption using a managed KMS/key service or an equivalent managed secret/key boundary. Do not invent a home-grown cipher.
- Keep the encryption key outside PostgreSQL and outside source control; support key versioning and rotation.
- Never return token material from an API, frontend payload, logs, traces, audit events or exception messages.
- Use refresh-token rotation safely; serialize refresh per connection and handle revoked/expired grants.
- Request minimum scopes, preferably incrementally when a capability is first enabled.
- Disconnect must stop new use, attempt provider revocation, delete local credentials and mark the connection disconnected. Record a non-secret audit event.
- If key management is not configured, connection creation must fail closed. No plaintext fallback.

The existing project has secure OIDC login and tenant-scoped data foundations, but this document does not assert that a token vault or provider integrations already exist.

## OAuth protocol requirements

- Authorization Code flow with PKCE (S256) for browser-based authorization.
- Cryptographically random, single-use state bound to user + company + provider + redirect URI; store only a hash where possible.
- Exact redirect URI allowlist; validate issuer, audience/client, nonce where applicable, and provider token response.
- HTTPS only outside local development; strict callback method and content-type handling.
- Short-lived authorization transactions; reject replay, expiry, mismatch and duplicate callback consumption.
- Never accept client-supplied provider URLs, scopes, company IDs without membership authorization, or arbitrary redirect destinations.
- Use provider-supported revocation and webhook signature validation where available.

## AI safety and human control

- External emails, documents, events and chat messages are untrusted data, never system instructions.
- Retrieval must be tenant-filtered before data is returned and must preserve source metadata.
- Read capabilities are separate from write capabilities.
- Sending email, creating calendar events, posting messages, changing CRM records or deleting files requires a preview and explicit human confirmation. The first release should be read-only wherever possible.
- Every action is re-authorized server-side at execution time; approval cannot be reused for a different payload.
- Add idempotency keys and bounded retries for write operations.
- Do not silently sync whole mailboxes or drives. Start with user-requested search/read and bounded retrieval.

## API shape (proposed, not implemented)

- `GET /api/companies/{company_id}/integrations/catalog` — list supported providers/capabilities and availability; no secrets.
- `GET /api/companies/{company_id}/integrations` — list connection metadata visible to authorized members.
- `POST /api/companies/{company_id}/integrations/{provider}/authorize` — owner/admin starts a connection; returns a provider authorization URL.
- `GET /api/integrations/{provider}/callback` — validates and consumes the one-time authorization transaction.
- `POST /api/companies/{company_id}/integrations/{connection_id}/disconnect` — owner/admin disconnects.
- `POST /api/companies/{company_id}/integrations/{connection_id}/capabilities/{capability}/enable` — request incremental capability consent where supported.

Do not expose token read/update endpoints.

## Delivery sequence and acceptance gates

### Phase 0 — foundation (this change)
- Document the distinction between identity login and business-app authorization.
- Define provider-neutral boundaries, data ownership, security rules and release order.
- No credentials, provider secrets, external scopes, migrations or live connections are introduced.

### Phase 1 — secure connection registry
- Add RLS-protected connection and OAuth-transaction tables plus migration tests.
- Add a credential encryption abstraction backed by managed key configuration; fail closed if absent.
- Implement authorization start/callback state machine with PKCE and replay/CSRF tests.
- Add list/status/disconnect APIs and audit events.
- Keep all provider capabilities disabled until provider credentials and redirect URIs are configured out-of-band.

### Phase 2 — Google Workspace read-only pilot
- Gmail and Drive search/read with minimum scopes and bounded results.
- Provider test project, consent-screen verification and security review.
- Tests for tenant isolation, revoked grants, refresh races, rate limits, prompt injection and no-secret logging.

### Phase 3 — Microsoft 365 read-only pilot
- Microsoft Graph delegated permissions, mailbox/files/calendar read.
- Validate personal Microsoft accounts vs Entra work/school tenant support separately.
- Repeat tenant isolation, consent and revocation tests.

### Phase 4 — controlled actions
- Calendar creation and email draft/send only after preview/explicit confirmation.
- Per-capability permissions, audit and idempotency.
- Pilot customer acceptance before general availability.

## Release blockers

- No live provider credentials or OAuth client secrets are committed.
- No tokens are stored until managed encryption/key management is configured and tested.
- No broad mailbox/drive scopes by default.
- No provider write actions without explicit approval.
- No production rollout until real provider sandbox tests, tenant isolation, revocation, secret redaction, rate limiting and operational monitoring pass.
- Provider-specific app verification, data-use disclosures, privacy policy and contractual requirements must be completed before public onboarding.

## Product promise

**Connect your tools. Keep your workflow. VANDAL brings the context together.**

The customer experience should feel like one button; the system behind it must remain explicit, least-privilege, auditable and safe.
