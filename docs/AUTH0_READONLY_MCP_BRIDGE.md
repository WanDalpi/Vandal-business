# VANDAL Auth0 Read-only MCP Bridge

## Status

Design approved for implementation in an isolated feature branch. This document does not authorize deployment, tenant changes, or production access.

## Goal

Give the VANDAL engineering assistant a narrowly scoped, auditable way to inspect the dedicated Auth0 non-production tenant so that configuration failures can be diagnosed from source data rather than screenshots.

The bridge is a separate service. It must not be mounted inside the public VANDAL Business API and must not share the application's runtime identity or production credentials.

## First use case

Diagnose the current non-production M2M token failure:

- Auth0 token endpoint returned HTTP 401 with OAuth error `access_denied`.
- Determine whether the M2M application exists and which non-secret authentication settings and grant types it has.
- Determine whether the expected API/resource server exists and its identifier.
- Determine whether an application grant authorizes the M2M client for that API.
- Read relevant Auth0 log events when the tenant exposes a useful event for the failed client-credentials request.

The bridge must never retrieve or display a client secret, signing key, private key, access token, refresh token, or credential material.

## Architecture

- A standalone remote MCP service, deployed separately from the VANDAL API.
- HTTPS only; no public unauthenticated MCP endpoint.
- MCP client authentication must use a supported OAuth-based flow with short-lived credentials. Do not invent a static shared-token scheme or place an MCP bearer token in source control.
- The bridge obtains a short-lived Auth0 Management API token server-side using a dedicated non-production M2M application.
- Auth0 Management API credentials are stored only in the hosting platform's secret manager.
- The service targets the dedicated Auth0 development tenant only.
- No production tenant, production database, or customer data access.

## Least-privilege Auth0 scopes

Request only the scopes required by enabled read tools:

- `read:clients` — inspect application configuration, excluding credential fields.
- `read:resource_servers` — inspect API identifiers and JWT configuration.
- `read:client_grants` — inspect which APIs and scopes are authorized for an M2M client.
- `read:logs` — inspect authentication diagnostics, only if required for the incident.

Never request `read:client_keys`, `read:client_credentials`, any `create:*`, `update:*`, or `delete:*` scope.

If a scope is unavailable or not needed by the first diagnostic, omit it. A 403 for an optional diagnostic must not cause the bridge to request broader access automatically.

## Tool allowlist

Initial MCP tools are read-only and narrowly scoped:

1. `auth0_get_application_summary(client_id)`
   - Fetch one known client by ID.
   - Return only an explicit allowlist: client ID, display name, app type, grant types, token endpoint authentication method, OIDC conformance flag, and safe JWT configuration fields if available.
   - Explicitly exclude all credential, signing, encryption, secret, and key fields.

2. `auth0_list_resource_servers()`
   - Return resource-server name, identifier, signing algorithm, token lifetime, and safe JWT profile metadata.
   - Exclude signing secrets and key material.

3. `auth0_list_client_grants(client_id)`
   - Return only the selected client's authorized API audience and granted scopes.
   - Do not expose unrelated tenant grants.

4. `auth0_list_recent_auth_events(client_id, since)`
   - Optional; bounded time window and result count.
   - Return only event type, timestamp, safe error code, and correlation ID.
   - Redact email addresses, IP addresses, user identifiers, tokens, and arbitrary log descriptions unless a later security review explicitly approves a field.

No generic URL fetch, arbitrary HTTP request, raw Management API proxy, shell, file access, or write tool is permitted.

## Enforcement requirements

- Implement an endpoint and HTTP-method allowlist in code; all Management API calls must be GET.
- Validate all inputs and cap result counts/time windows.
- Enforce a fixed Auth0 tenant domain from server configuration; never accept a tenant URL from a tool argument.
- Validate TLS and use bounded timeouts.
- Never log Authorization headers, Management API tokens, client secrets, or raw unredacted response bodies.
- Redact before data reaches MCP output, not merely in UI presentation.
- Fail closed on missing configuration, invalid tenant, unexpected response shape, or unavailable authorization.
- Add request IDs and audit metadata without logging sensitive payloads.
- Add tests proving that write methods are impossible, sensitive fields are removed, tenant override is rejected, and failures do not leak credentials.

## Deployment and ChatGPT connection

The MCP endpoint must be reachable over HTTPS from ChatGPT and must implement a supported remote MCP authentication flow. A local STDIO-only MCP process is not sufficient for the Android ChatGPT client.

Before deployment, verify the current ChatGPT custom connector requirements and the selected hosting platform's OAuth support. Keep the service in a separate non-production environment. Do not deploy the bridge to the VANDAL public API host unless isolation, authentication, rate limiting, network policy, and secret handling have been reviewed.

## Existing Auth0 tooling assessment

Auth0 publishes a self-hosted MCP server with a read-only mode. Its upstream repository currently labels the self-hosted server beta and says it is not recommended for production or critical workloads. It is also designed primarily as a local process. It may be useful for a local engineering experiment, but it is not accepted as the production remote bridge without a separate security and compatibility review.

## Rollout gates

1. Review this design and select an isolated hosting target.
2. Implement the service and automated security tests.
3. Review the MCP authentication flow and ChatGPT connector compatibility.
4. Create a dedicated non-production M2M integration with only the approved read scopes.
5. Deploy to staging only after explicit approval.
6. Connect ChatGPT and verify the four read tools.
7. Use the bridge to diagnose the existing Auth0 401.
8. Keep all write operations disabled. Any future write capability requires a separate design, separate identity, and explicit approval.

## Non-goals

- No changes to the existing VANDAL BUSINESS login application.
- No creation, update, deletion, or deployment of Auth0 resources.
- No production access.
- No automatic remediation of tenant settings.
