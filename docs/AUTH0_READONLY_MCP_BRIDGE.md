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


## Implemented service boundary

The feature branch now contains an initial Python service implementation:

- `auth0_bridge/client.py`: fixed-tenant Auth0 Management API client. Its only Management API operation is GET; token acquisition is limited to the fixed tenant Management API audience. Response fields are allowlisted before return.
- `auth0_bridge/auth.py`: Auth0 RS256 JWT resource-server verifier. It checks issuer, API audience, expiry, issued-at, subject, allowed OAuth client ID, and the `auth0:read` scope. Unknown clients and invalid tokens fail closed.
- `auth0_bridge/server.py`: Streamable HTTP MCP server exposing only the four documented read tools. It has no generic request, shell, file, or write tool.
- Automated tests cover the Management API response filtering and OAuth token restrictions.

The service is intentionally not deployable until all required environment values are supplied. Importing the ASGI app without them fails closed.

## Runtime configuration (secret manager only)

Non-secret configuration:

- `AUTH0_BRIDGE_ISSUER`: exact Auth0 issuer, for example `https://YOUR_TENANT.eu.auth0.com/` (keep the trailing slash).
- `AUTH0_BRIDGE_PUBLIC_URL`: canonical public HTTPS MCP endpoint ending in `/mcp`.
- `AUTH0_BRIDGE_API_AUDIENCE`: must exactly equal `AUTH0_BRIDGE_PUBLIC_URL`. Create the dedicated Auth0 API with this exact identifier; it is the audience ChatGPT requests via the MCP `resource` parameter, not the Auth0 Management API audience.
- `AUTH0_BRIDGE_ALLOWED_CLIENT_IDS`: comma-separated allowlist containing only the dedicated ChatGPT OAuth application client ID(s).
- `AUTH0_BRIDGE_MGMT_TOKEN_AUTH_METHOD`: `client_secret_basic` or `client_secret_post`, matching the dedicated Management API M2M application's configured token endpoint method.
- `AUTH0_BRIDGE_MGMT_SCOPES`: optional space-separated allowlist; defaults to `read:clients read:resource_servers read:client_grants`. Add `read:logs` only if event diagnostics are explicitly needed. The client rejects every non-read scope and requests this exact scope set from Auth0.

Secrets (never commit these):

- `AUTH0_BRIDGE_MGMT_CLIENT_ID`
- `AUTH0_BRIDGE_MGMT_CLIENT_SECRET`

The Management API M2M application and the ChatGPT OAuth application are two different identities:

1. The Management API M2M identity is server-side only and receives only `read:clients`, `read:resource_servers`, `read:client_grants`, and optionally `read:logs`. It must not receive client key/credential read scopes or any write scope.
2. The ChatGPT OAuth application is a dedicated interactive application. Its access token must target the dedicated bridge API audience and contain `auth0:read`. Configure Authorization Code with PKCE and allow only the exact redirect URI shown by the ChatGPT custom MCP connection UI. Do not reuse the existing VANDAL BUSINESS login app for this bridge.

## OAuth and ChatGPT compatibility gate

ChatGPT custom MCP connections use the MCP OAuth authorization-code + PKCE flow and require protected-resource metadata, authorization-server discovery, a matching resource/audience, and a token that the MCP server verifies on every request. The SDK supplies the resource-server metadata/challenge plumbing; Auth0 remains the authorization server.

**Auth0-specific compatibility gate:** ChatGPT sends the MCP resource identifier using RFC 8707's `resource` parameter. Auth0 historically used `audience`; its Resource Parameter Compatibility Profile must be enabled for the tenant so Auth0 maps the incoming `resource` to the access-token audience. Create the dedicated Auth0 API with an identifier exactly matching the MCP public URL. Do not change the tenant-wide Default Audience. This setting must be reviewed before enabling because it is a tenant-level configuration. If it is unavailable or not enabled, OAuth must not be considered ready.

Before creating or changing any Auth0 application, verify the current ChatGPT connection's client-registration mode (pre-registered client, CIMD, or DCR) and confirm that the selected Auth0 tenant/application supports it. Do not guess callback URLs or enable broad redirects. The exact ChatGPT callback must be copied from its connection setup screen.

No deployment, Auth0 application creation, or Auth0 configuration change is authorized by this implementation PR.


## Isolated container build

The bridge has its own dependency file and Dockerfile; it does not install or copy the VANDAL Business API:

- Build: `docker build -f Dockerfile.auth0-bridge -t vandal-auth0-bridge:staging .`
- Runtime dependencies: `requirements-auth0-bridge.txt` only.
- Dockerfile-specific build exclusions: `Dockerfile.auth0-bridge.dockerignore`.
- Runtime user: unprivileged UID/GID 10001.
- No source-control secrets, test suite, application source, or main API dependencies are copied into the image.
- Streamable HTTP is stateless, request bodies are capped at 1 MiB, and the MCP host header is restricted to the configured public service host.
- The image build workflow only builds locally in GitHub Actions; it does not publish to a registry or deploy.

The bridge is migrated to the current MCP Python SDK 2.x line and pins the SDK at 2.4.1. The main VANDAL API dependency set remains separate.

## Hosting decision for staging

**Selected candidate: Google Cloud Run, region `europe-west3` (Frankfurt).** This is a hosting recommendation, not an account connection or deployment authorization.

Why this is the best first staging target:

- The Cloud Run region list includes Frankfurt (`europe-west3`); Cloud Run stores customer data associated with the resource in its selected region.
- It runs the isolated Docker image and can scale to zero with request-based billing. Its published free tier includes 2 million requests, 180,000 vCPU-seconds, and 360,000 GiB-seconds per month; regional rates, outbound traffic, Artifact Registry, Secret Manager and other Google Cloud charges can still apply.
- Secret Manager is the recommended storage for runtime secrets. The Cloud Run service identity can receive Secret Manager Secret Accessor on only the two bridge-specific secrets.
- It can be capped at one staging instance initially, reducing cost and limiting the blast radius.

Initial staging profile (not deployed):

- Region: `europe-west3` (Frankfurt).
- Request-based billing; minimum instances 0; maximum instances 1.
- 1 vCPU, 512 MiB RAM; concurrency 10; request timeout 30 seconds.
- HTTPS via the default Cloud Run service URL; no custom domain required for the first test.
- Cloud Run ingress must permit ChatGPT's remote MCP requests. The Cloud Run Invoker IAM check must be disabled for this endpoint so ChatGPT can receive the OAuth challenge; **all MCP tool access remains protected by the bridge's Auth0 OAuth verifier**. Do not expose any other service or management endpoint.
- Dedicated runtime service account; grant Secret Manager Secret Accessor only on the two bridge secrets. Store the secrets in Secret Manager, pin versions when injected as environment variables, and do not place secrets in build arguments or the image.
- Add a billing budget alert before the first deployment. A budget alert is monitoring, not a hard spending cap.

Why not the alternatives for this first staging run:

- Render: simpler dashboard and Docker deployment, but its free service sleeps after 15 idle minutes and can take about a minute to wake; its paid always-on service starts at $7/month. Good fallback if Google Cloud account setup is a blocker.
- Fly.io: has a Frankfurt region and runs containers in Firecracker microVMs, but requires more direct machine/network operations than we need for this small staging bridge.

Official platform references:
- Google Cloud Run regions: https://docs.cloud.google.com/run/docs/locations
- Cloud Run pricing: https://cloud.google.com/run/pricing
- Cloud Run Secret Manager integration: https://docs.cloud.google.com/run/docs/configuring/services/secrets
- Cloud Run container deployment: https://docs.cloud.google.com/run/docs/deploying
- Render Docker and pricing: https://render.com/docs/docker and https://render.com/pricing
- Render free service behavior: https://render.com/hosting/docker
- Fly.io regions: https://docs.fly.io/reference/regions

Before deploying, the owner must confirm access to a Google Cloud project with billing enabled. If no such project is available, use Render as the documented fallback rather than silently creating a new paid cloud account. No Google Cloud project, service, registry, or secret has been created by this PR.

## Staging rollout gates

1. Require green unit tests, dependency audit, CodeQL, and isolated Docker build on the same commit.
2. Review the Docker image and its build context; verify that no main API code or secret files are present.
3. Confirm the Google Cloud project, billing account, Frankfurt region, and budget alert with the owner.
4. Create only the dedicated bridge service account and two bridge-specific secrets after explicit approval.
5. Deploy one staging revision with no production credentials and no Auth0 write scopes.
6. Verify unauthenticated requests receive an OAuth challenge and cannot invoke tools; verify an approved test client can invoke only the four read tools.
7. Only after these checks, proceed to the separate ChatGPT OAuth application and connector setup.


## Auth0-native MCP options reviewed

On 25 December 2026, the official Auth0 Python MCP helper package `auth0-ai-mcp` is published as pre-release `1.0.0b0`; its PyPI page explicitly warns that the pre-release may not be stable for production. It is therefore not added to this staging bridge yet. The bridge uses the stable MCP Python SDK 2.4.1 plus a narrowly scoped, independently tested RS256 verifier. Re-evaluate the Auth0 helper after it reaches a stable release and after reviewing its exact middleware, token and metadata behavior.

Auth0's hosted MCP Management Server entered Early Access in December 2026. Its announced initial supported clients are Claude Code, Claude.ai, VS Code with GitHub Copilot, and Opencode; ChatGPT is not listed. It also exposes a wider management surface than this bridge needs. It is not a replacement for the ChatGPT-targeted, read-only allowlist in this project at this time.

Before the ChatGPT connection is configured, the Auth0 tenant review must include both:
- Resource Parameter Compatibility Profile, so RFC 8707 `resource` is mapped to the API audience.
- Include Issuer in Authorization Responses, to support authorization-response issuer validation and reduce OAuth mix-up risk.

The dedicated bridge API must define the `auth0:read` scope. The interactive ChatGPT client must request that scope for the exact bridge API audience. These tenant-level settings remain unchanged until the separate configuration approval gate.


## ChatGPT connection eligibility gate

OpenAI's current custom MCP server connection documentation (checked 25 December 2026) states that custom MCP connections are available on ChatGPT Business and Enterprise/Edu workspaces and are configured from ChatGPT on the web; custom MCP connections are not available in the mobile app. The workspace role and policy must also permit creating custom MCP connections.

Before creating the dedicated interactive Auth0 OAuth application, confirm that the target ChatGPT account/workspace has this capability and that the person connecting has permission. If the account is on a plan without custom MCP access, stop here; do not create Auth0 OAuth resources or assume an upgrade is already authorized.

For the eventual OAuth setup:
- Use Authorization Code with PKCE and the exact callback URI displayed by ChatGPT's own custom MCP connection dialog. Never guess or reuse a generic callback.
- Ensure Auth0 issues refresh tokens and advertises the `offline_access` scope in discovery. OpenAI warns that without offline/refresh access, the connection may stop working when the initial access token expires.
- Keep the ChatGPT OAuth application separate from both the existing VANDAL BUSINESS Web app and the server-side Management API M2M app.
- Do not configure or enable any tenant-level OAuth settings until the ChatGPT eligibility and exact connection metadata have been confirmed.
