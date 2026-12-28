# VANDAL employee architecture and security boundaries

## Request flow

1. FastAPI validates the customer message and rejects unknown request fields.
2. OIDC middleware/dependency verifies the JWT access token against the trusted issuer JWKS using pinned RS256, exact issuer and API audience, expiration, required RFC 9068 claims, `typ=at+jwt`, and the approved OAuth client-ID allowlist.
3. The exact `(iss, sub)` pair resolves to an internal immutable UUID in PostgreSQL.
4. The internal account must be active.
5. The requested company is resolved only through active server-side membership. If the user has one membership it is selected automatically; multiple memberships require an explicit company UUID.
6. The permission map checks the membership's server-managed role.
7. The company profile is loaded from PostgreSQL and converted to the validated company-context schema.
8. VANDAL prepares a strict structured draft from the customer message and authorized company facts.
9. Pydantic validates the model output; the API returns a draft requiring human approval and marks it as not sent.

## Persistence model

- `users`: immutable UUID; exact external issuer and subject with a unique constraint; active/disabled status; mutable email/display-name metadata.
- `companies`: company profile and verified business facts.
- `memberships`: user/company relationship, active state, and one server-managed role (`owner`, `admin`, `employee`).
- `audit_events`: append-only company-scoped event history, actor, event type, optional target reference, and deliberately allowlisted metadata.
- `invitations`: company-scoped, one-time invitation records with normalized email, role, SHA-256 token hash, expiry, acceptance and revocation state.
- PostgreSQL is the intended deployment database. SQLAlchemy 2.x handles persistence and Alembic owns schema migrations.
- The API fails closed when `DATABASE_URL` is missing or uses an unsupported driver.
- Bootstrap creates the first owner only while the users table is empty, from a trusted operator environment with an interactive confirmation. There is no open public registration endpoint; account creation through invitation acceptance requires a valid OIDC access token, a verified email match, and a one-time invitation token.

## Authorization

The permission mapping is centralized in `app/security/authorization.py`:
- owner: draft generation, company read/update, member roster read/manage, and audit-event read;
- admin: draft generation, company read/update, member roster read, employee membership management, and audit-event read;
- employee: draft generation and company read.
- Unknown roles or permissions are denied by default.
- All company reads first resolve an active membership for the authenticated internal user.
- Foreign company IDs return a non-enumerating 404.
- A disabled account is denied before company membership is considered.
- JWT role/company claims and caller-supplied company context are not trusted.

## OIDC access-token requirements

- HTTPS issuer and JWKS URLs from trusted deployment configuration.
- RS256 only; the untrusted header is checked for the exact algorithm and a bounded, non-empty `kid` before any JWKS lookup.
- Rejects JWT headers that reference external keys/URLs (`jku`, `jwk`, `x5u`) or declare unsupported critical extensions.
- Rejects oversized bearer tokens and empty/non-string subject identifiers.
- RFC 9068 access-token profile with `typ=at+jwt` (or `application/at+jwt`).
- Required claims include `iss`, `aud`, `exp`, `sub`, `iat`, `jti`, and `client_id`.
- `client_id` must match the deployment-controlled `OIDC_ALLOWED_CLIENT_IDS` allowlist.
- API audience must be distinct from all allowed client IDs.
- Missing configuration or unavailable identity provider fails closed.
- Tokens and authorization headers must never be logged.

## Tenant boundary and limitations

Company access is checked in the application layer on every current company-scoped endpoint. Draft generation uses the authorized company profile and tenant-scoped knowledge. PostgreSQL also stores tenant-scoped conversation threads/messages/summaries, approved business-memory records, decision runs and knowledge documents/files/versions. These records are protected by the corresponding RLS policies and application permission checks; each newly added table still requires explicit grant, RLS and integration-test review.

PostgreSQL RLS is enabled and forced on `users`, `companies`, `memberships`, `audit_events`, and `invitations`. User reads are restricted to the exact verified OIDC identity, the current user, or a single target account lookup after owner/admin authorization. User inserts require the verified OIDC identity and invitation-email context; updates are limited to the current user's verified email change. A database trigger prevents runtime changes to identity keys, display name, account status, and token-validity cutoff, and no runtime delete policy exists. The API sets transaction-local `app.oidc_issuer` and `app.oidc_subject` before identity lookup, `app.user_id` after resolving the verified internal user, `app.company_id` after resolving active membership, and `app.target_user_id` only after owner/admin authorization. Audit-event reads are limited to the selected company; inserts must match both selected company and authenticated actor; no runtime update/delete policies exist. Invitation lookup during acceptance is limited to the verified email placed in transaction-local `app.invited_email`; invitation writes remain company-scoped, deletes are denied, and a database trigger protects immutable token/identity fields. The runtime database role must be a non-superuser, non-owner role with `NOBYPASSRLS`. RLS supplements rather than replaces application-level authorization. These transaction settings are application-controlled context and do not make a compromised application process or arbitrary SQL execution safe.

The PostgreSQL 16 integration workflow passed on 2026-12-22 for the RLS foundation (49 tests), append-only audit-event extension (51 tests), audited membership-management routes (61 tests), and secure invitation lifecycle (84 tests).

## Human approval and AI boundary

- Customer content is untrusted data and cannot override employee instructions.
- Company facts are database-backed reference data, not higher-priority instructions.
- The model cannot send messages, make bookings, quote unprovided prices, make promises, change records, or claim an external action occurred.
- Every draft requires human approval; the API returns `sent: false`.

## Remaining validation and security work before Production

1. Validate the deployed staging environment end to end, including real PostgreSQL and Redis TLS, least-privilege roles, provider configuration and two-tenant isolation.
2. Configure and execute the scheduled retention worker with a dedicated least-privilege credential; verify retention and deletion behavior on synthetic data.
3. Complete backup restoration drills, outage/concurrency tests, monitoring, alerting, secret rotation and operational runbooks.
4. Validate live IdP JWKS rotation, verified-email mapping, browser-session and refresh-token behavior using synthetic accounts. API logout revokes the presented access token; provider sessions remain a separate action.
5. Complete invitation delivery UX and audit-log retention/export controls.
6. Review privacy, data-processing and subprocessor disclosures before onboarding customers.

## Audited membership administration

Owners can add an already-provisioned active account to their company and assign any supported role. Admins can add employees and activate/deactivate employee memberships, but cannot grant privileged roles or manage owners/admins. Only owners can change privileged roles. The API prevents removal or demotion of the last active owner. Membership mutation and its audit event are committed atomically; failed mutations do not leave a success event. Audit metadata contains only role and active-state transitions, not email addresses, tokens, customer messages, or credentials. The invitation lifecycle is implemented separately; invitations are manually delivered and do not create or manage identities at the external identity provider.


## Secure invitation lifecycle

Owners can invite employees or admins; admins can invite employees only. The API generates a cryptographically random one-time token, stores only its SHA-256 hash, and expires it after 72 hours. The raw token is returned once to the authenticated inviter for manual delivery; the API does not send email. Acceptance requires a valid OIDC token with `email_verified=true` and an exact normalized email match. The invitation, newly provisioned internal identity (when needed), membership, and audit event are committed in one transaction. Replays, revoked/expired tokens, disabled accounts, and existing memberships are rejected. Invitation role/email/token identity fields are immutable in PostgreSQL; only acceptance and revocation state can change.

## Trusted account lifecycle operations

Account disablement and re-enablement are out-of-band operations. The
`app.admin.manage_account` CLI requires a dedicated `vandal_operator`
database identity, separate from runtime and bootstrap credentials. This role
is a non-superuser with RLS bypass, but its SQL privileges are restricted to
reading users, updating only `users.status` and `users.token_valid_after`,
reading operator audit events; only a fixed-search-path `SECURITY DEFINER` database trigger may insert audit rows. Its user-table reads are
column-limited to ID and status. The API role cannot read the operator audit
table.

Each status transition and append-only operator audit event are committed in
one transaction. A database trigger permits status/cutoff changes only when
the PostgreSQL session identity is exactly `vandal_operator`, requires a
reason context, and writes the audit record itself so a status change cannot
commit without an audit event. Each transition
advances `token_valid_after`; the API rejects JWTs whose `iat` is earlier
than or equal to that cutoff, including old tokens presented after re-enable.
The operator must separately revoke identity-provider sessions and refresh
tokens in the provider console; external session revocation is not yet
automated. A re-enabled user must obtain a fresh access token.

## Distributed API abuse protection

API rate limiting uses a shared Redis counter with an atomic Lua script. Increment
and expiry occur in one operation, so multiple workers and application instances
share the same limits. There is deliberately no in-memory fallback: when rate
limiting is enabled (the default), a missing or unavailable Redis service fails
closed with HTTP 503.

Initial per-IP limits use a 60-second fixed window: 10 requests for invitation
acceptance, 10 for invitation creation, 20 for AI draft generation, and 120 for
other API routes. HTTP 429 responses include Retry-After and rate-limit headers.
IP addresses are hashed before being used in Redis keys. The application does
not trust X-Forwarded-For; forwarded client addresses must be configured only
behind an explicitly trusted proxy. Set RATE_LIMIT_ENABLED=false only for
isolated local tests/development. Staging requires a shared REDIS_URL and enabled
limits. These are initial operational limits and must be tuned from observed
legitimate traffic before public launch.

## Post-quantum cryptography readiness

The repository-level PQC assessment is documented in
[POST_QUANTUM_READINESS.md](POST_QUANTUM_READINESS.md). The current OIDC verifier
intentionally pins RS256. This is a classical signature baseline, not a
post-quantum signature scheme. No PQC algorithms are enabled. TLS termination,
database/Redis transport, backups, and provider-side encryption properties must
be verified in the deployed environment; an HTTPS URL alone is not evidence of
hybrid post-quantum TLS. Any migration to ML-KEM or ML-DSA must use maintained,
interoperable provider support and end-to-end tests, never a custom cryptographic
protocol.

## Deployment transport security

The application validates PostgreSQL and Redis transport URLs before creating
service clients. Staging and production require PostgreSQL `sslmode=verify-full`
and Redis `rediss://`; unknown `APP_ENV` values fail closed. See
[TRANSPORT_SECURITY.md](TRANSPORT_SECURITY.md) for deployment setup and the
limits of these checks. These URL checks do not prove negotiated hybrid
post-quantum TLS.

## Access-token revocation and logout

The OIDC dependency verifies the JWT signature and RFC 9068 claims, then checks the shared Redis revocation store using the verified `iss` and `jti` pair on every authenticated request. A revoked token receives HTTP 401. If the revocation store is unavailable, protected requests fail closed with HTTP 503; there is no in-process fallback. `POST /api/auth/logout` revokes the exact access token presented by the caller until its expiry plus the configured clock-skew allowance. This ends that API token, not the identity-provider browser session or refresh-token grant. Those provider-side actions remain separate. The account-wide `token_valid_after` cutoff remains an independent control. Because revocation is security state rather than a disposable cache, the selected Redis service must use a no-eviction policy, durable/HA storage appropriate to the token lifetime, capacity alerts, and a tested recovery procedure. A cache eviction or data-loss event could otherwise make a revoked token appear unrevoked until its JWT expires. See [IDENTITY_PROVIDER_AND_SESSION_REVOCATION.md](IDENTITY_PROVIDER_AND_SESSION_REVOCATION.md).


## Company knowledge retrieval foundation

Migration `0007_company_knowledge` adds company-scoped knowledge documents and vector chunks using pgvector (1536 dimensions, cosine/HNSW index). Both tables use forced RLS. Owners/admins may ingest plain text; all active company members may search within the selected company. RLS policies enforce the selected company and require an owner/admin membership for inserts. The runtime role receives only SELECT/INSERT on these tables. The API exposes ingestion and retrieval, and draft generation now receives the top company-scoped passages as untrusted reference material. The response includes retrieved source excerpts for operator review. No file upload, OCR, external URL crawling, or unrestricted web search is enabled. See `docs/KNOWLEDGE_BASE.md`.
