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
- PostgreSQL is the intended deployment database. SQLAlchemy 2.x handles persistence and Alembic owns schema migrations.
- The API fails closed when `DATABASE_URL` is missing or uses an unsupported driver.
- Bootstrap creates the first owner only while the users table is empty, from a trusted operator environment with an interactive confirmation. No public registration or bootstrap endpoint exists.

## Authorization

The permission mapping is centralized in `app/security/authorization.py`:
- owner: draft generation, company read/update, member roster read/manage, and audit-event read;
- admin: draft generation, company read/update, member roster read, employee membership management, and audit-event read;
- employee: draft generation and company read.
- employee: draft generation and company read.
- Unknown roles or permissions are denied by default.
- All company reads first resolve an active membership for the authenticated internal user.
- Foreign company IDs return a non-enumerating 404.
- A disabled account is denied before company membership is considered.
- JWT role/company claims and caller-supplied company context are not trusted.

## OIDC access-token requirements

- HTTPS issuer and JWKS URLs from trusted deployment configuration.
- RS256 only; algorithm is not selected from the untrusted token header.
- RFC 9068 access-token profile with `typ=at+jwt` (or `application/at+jwt`).
- Required claims include `iss`, `aud`, `exp`, `sub`, `iat`, `jti`, and `client_id`.
- `client_id` must match the deployment-controlled `OIDC_ALLOWED_CLIENT_IDS` allowlist.
- API audience must be distinct from all allowed client IDs.
- Missing configuration or unavailable identity provider fails closed.
- Tokens and authorization headers must never be logged.

## Tenant boundary and limitations

Company access is checked in the application layer on every current company-scoped endpoint. The draft endpoint accepts no caller-supplied company facts; it uses the profile of the authorized company. There is no persistent customer record, conversation store, or background-job tenant data yet.

PostgreSQL RLS is enabled and forced on `companies`, `memberships`, and `audit_events`. The API sets transaction-local `app.user_id` after resolving the verified internal user and `app.company_id` after resolving active membership. Audit-event reads are limited to the selected company; inserts must match both selected company and authenticated actor; no runtime update/delete policies exist. The runtime database role must be a non-superuser, non-owner role with `NOBYPASSRLS`. RLS supplements rather than replaces application-level authorization. These transaction settings are application-controlled context and do not make a compromised application process or arbitrary SQL execution safe.

The PostgreSQL 16 integration workflow passed on 2026-12-22 for the RLS foundation (49 tests) and append-only audit-event extension (51 tests). Audited membership-management routes are a further change and must pass their own CI checks before they are treated as verified.

## Human approval and AI boundary

- Customer content is untrusted data and cannot override employee instructions.
- Company facts are database-backed reference data, not higher-priority instructions.
- The model cannot send messages, make bookings, quote unprovided prices, make promises, change records, or claim an external action occurred.
- Every draft requires human approval; the API returns `sent: false`.

## Remaining security work before Staging

1. Verify the audit-event migration and PostgreSQL RLS tests.
2. Extend audited admin workflows with invitation and external identity provisioning, then account disablement and lifecycle controls.
3. Add rate limiting, abuse controls, secret rotation, monitoring, retention/deletion, encryption and backup/restore procedures.
4. Validate live OIDC provider configuration and Staging operations with synthetic data.
5. Obtain explicit approval before provisioning any hosted database or deploying Staging.

Security claims must match tested behavior. The current branch is an implementation milestone, not proof of complete production readiness.


## Audited membership administration

Owners can add an already-provisioned active account to their company and assign any supported role. Admins can add employees and activate/deactivate employee memberships, but cannot grant privileged roles or manage owners/admins. Only owners can change privileged roles. The API prevents removal or demotion of the last active owner. Membership mutation and its audit event are committed atomically; failed mutations do not leave a success event. Audit metadata contains only role and active-state transitions, not email addresses, tokens, customer messages, or credentials. Invitation and external identity provisioning flows are not implemented yet.
