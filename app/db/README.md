# Database setup (pre-staging)

The API requires PostgreSQL for account and company authorization. The
application connection must use a dedicated non-superuser, non-owner role with
`NOBYPASSRLS`. It deliberately fails closed when `DATABASE_URL` is missing
or does not use the `postgresql+psycopg://` SQLAlchemy driver. Staging/Production additionally require `sslmode=verify-full` and an explicit `APP_ENV`.

## Credentials and migration workflow

1. Provision PostgreSQL only in an explicitly approved environment.
2. Create a dedicated application role. It must not be a superuser, table
   owner, or have `BYPASSRLS`. Grant only the required schema and table
   privileges. Configure its connection as `DATABASE_URL` for the API.
3. Create a separate migration role with only the DDL privileges required by
   the reviewed Alembic migrations. The Alembic environment now requires
   `MIGRATION_DATABASE_URL` and refuses to fall back to `DATABASE_URL`. Run
   `alembic upgrade head` only from a trusted migration job with that variable
   set. Never give the API process migration credentials.
4. The one-time owner bootstrap uses `BOOTSTRAP_DATABASE_URL` and requires the
   dedicated non-superuser `vandal_bootstrap` role with `BYPASSRLS` but only
   `SELECT(id)` on users and `INSERT` on users, companies, memberships, and
   audit_events. Use it only from a trusted operator environment; never set
   it in the running API service. The command checks the exact role, requires
   interactive confirmation, writes an audit event atomically, and refuses to
   run if any user already exists. Revoke the bootstrap login after use.
5. Use TLS as required by the provider. In Staging/Production, runtime,
   migration, bootstrap, and operator URLs must use `sslmode=verify-full` with a trusted CA. Never
   commit database URLs or paste
   credentials into chat. Rotate and revoke temporary migration/bootstrap
   credentials after provisioning.

Create the one-time bootstrap role from a trusted DBA session:

```sql
CREATE ROLE vandal_bootstrap LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOINHERIT BYPASSRLS;
GRANT CONNECT ON DATABASE vandal TO vandal_bootstrap;
GRANT USAGE ON SCHEMA public TO vandal_bootstrap;
GRANT SELECT (id) ON users TO vandal_bootstrap;
GRANT INSERT ON users, companies, memberships, audit_events TO vandal_bootstrap;
```

This role intentionally bypasses RLS only for the one-time provisioning
operation. It receives no UPDATE, DELETE, operator-audit, or broad SELECT
privileges. The CLI verifies the exact `vandal_bootstrap` session/current role, requires `BYPASSRLS` without superuser/create/replication/inheritance privileges or role memberships, and serializes first-owner attempts with a transaction-scoped PostgreSQL advisory lock.

## Runtime application grants

After migrations, grant only the privileges required by the current API. The
following is the CI-verified baseline for role `vandal_app`:

```sql
GRANT CONNECT ON DATABASE vandal TO vandal_app;
GRANT USAGE ON SCHEMA public TO vandal_app;

GRANT SELECT ON users, companies, memberships, audit_events, invitations TO vandal_app;
GRANT INSERT ON users, memberships, audit_events, invitations TO vandal_app;
GRANT UPDATE (email, updated_at) ON users TO vandal_app;
GRANT UPDATE (role, is_active) ON memberships TO vandal_app;
GRANT UPDATE (accepted_by_user_id, accepted_at, revoked_at) ON invitations TO vandal_app;

REVOKE ALL ON operator_audit_events FROM vandal_app;
```

The runtime role receives no company insert/update/delete, no user delete,
no membership delete, no invitation delete, and no audit-event update/delete.
Do not use broad `GRANT ALL ON ALL TABLES` or broad default privileges: a
future sensitive table must not become accessible to the API automatically.
Every new table requires an explicit reviewed grant decision and corresponding
RLS/integration tests.

## Production migration policy

Alembic downgrade is used only in disposable CI/test databases. Several
historical downgrades deliberately remove protections or data: they can disable
RLS, drop audit/invitation tables, or remove the account token-validity cutoff.
In particular, downgrading the account-lifecycle migration can remove the
cutoff that prevents old access tokens from becoming valid after an account is
re-enabled.

Staging/Production schema changes are forward-only. For a failed deployment,
stop traffic or disable the affected feature, restore from a verified backup
only when necessary, and apply a reviewed forward-fix migration. Never use
`alembic downgrade` as the routine production rollback procedure. A database
backup is not considered verified until a restore drill has succeeded.

## Row-level security

Migration `0002_tenant_rls` enables and forces PostgreSQL RLS on
`companies` and `memberships`. Migration `0003_audit_events` adds an
append-only, tenant-scoped `audit_events` table with forced RLS. Migration
`0004_invitations` adds hashed one-time invitations with forced RLS. Migration
`0005_user_rls` enables forced RLS on the global identity directory. Migration
`0006_operator_account_lifecycle` adds a token-validity cutoff and a separate,
append-only operator audit log.

- The API sets `app.oidc_issuer` and `app.oidc_subject` from the verified
  token before looking up the exact `(iss, sub)` identity.
- The API sets `app.user_id` only after resolving an active internal user.
- The API sets `app.company_id` only after resolving an active membership
  for that user and the requested company.
- The API sets `app.target_user_id` only after owner/admin authorization for
  a single requested membership target.
- These values are set with PostgreSQL `set_config(..., true)`, so they are
  transaction-local and cannot leak through pooled connections into another
  request.
- Before a company is selected, the user can see only their own membership
  and companies for which they have an active membership.
- After company selection, queries are restricted to that company. The API
  still enforces role permissions; RLS is an additional tenant boundary, not
  a replacement for application authorization.
- Audit events can be read only in the selected company and inserted only
  when both company and actor match the transaction context. The runtime role
  has no RLS policy for updating or deleting audit events.
- Invitations can be read by the selected company or during acceptance only
  after the API sets `app.invited_email` from a verified OIDC email claim.
  Creation must match the selected company and inviter; updates are limited to
  the selected company; deletes have no runtime RLS policy. Immutable
  invitation identity fields are additionally protected by a PostgreSQL
  trigger.
- `users` is protected by RLS: reads are limited to the exact verified OIDC
  identity, the current user, or one target user selected after owner/admin
  authorization. Inserts require the verified OIDC identity and invitation
  email context. Updates are limited to the current user changing email to
  the verified invitation email; a trigger prevents runtime changes to
  identity keys, display name, account status, or token-validity cutoff.
  There is no runtime delete policy. The first-owner bootstrap uses a separate
  trusted provisioning credential.
- Missing context denies access to RLS-protected tables. The runtime role must
  never be a superuser, table owner, or have `BYPASSRLS`; PostgreSQL superusers
  and bypass roles are not constrained by RLS.

## First owner bootstrap

Run from a trusted operator environment with `BOOTSTRAP_DATABASE_URL` set:

```bash
APP_ENV=staging BOOTSTRAP_DATABASE_URL='postgresql+psycopg://vandal_bootstrap:...@db-host/vandal?sslmode=verify-full' python -m app.admin.bootstrap_owner \
  --issuer "https://YOUR-TENANT/" \
  --subject "YOUR-EXACT-OIDC-SUBJECT" \
  --company-name "Your Company GmbH" \
  --industry "Your industry"
```

The issuer and subject must be copied from the identity provider's trusted
admin console. Do not use email as the identity key. Record the generated
company UUID in secure company admin records.

## Current authorization behavior

- Internal users are matched by the exact pair `(iss, sub)`.
- Disabled accounts are denied even when the external JWT remains valid.
- Every trusted account status change advances `token_valid_after`; access
  tokens with an earlier or equal `iat` remain invalid even after re-enabling.
  The user must obtain a fresh access token.
- Active memberships and database-owned roles govern access; token role
  claims are ignored.
- Company access is checked on every company-scoped route.
- Employees can generate drafts and read their company profile.
- Only owner/admin can read the company member roster and audit events.
- Owners can manage all company memberships; admins can manage employee memberships only. Only owners can grant admin or owner roles.
- Membership changes and their audit events commit in the same database transaction. A company cannot lose its last active owner.
- Owners may invite employees or admins; admins may invite employees only. Invite acceptance requires an exact verified OIDC email match.
- Invitation tokens are random, one-time, expire after 72 hours, and are stored only as SHA-256 hashes. The raw token is returned once to the authenticated inviter; the API does not send email or perform external delivery.
- Invitation acceptance provisions a user only after verified email and a valid invitation, then creates the membership and audit event atomically.
- Multiple active memberships require an explicit `company_id`; a foreign
  company returns a non-enumerating 404.
- Draft company context is loaded from the authorized database company, not
  supplied by the request.

PostgreSQL RLS on all tenant and identity tables, invitation policy/trigger enforcement, migration-role isolation, and migration upgrade/downgrade are covered by a dedicated PostgreSQL CI service and restricted roles. Downgrade coverage is disposable-test-only; Staging/Production remain forward-only. RLS tests must run
against PostgreSQL, never SQLite or a superuser connection. Audit metadata
must be deliberately allowlisted: never store access tokens, credentials,
raw customer messages, payment data, or unnecessary personal information.
Audit retention, export, backup, monitoring, invitation delivery UX, and tamper-evident external archival remain operational work before production.

 
## Trusted account lifecycle operations

Account enable/disable is deliberately not exposed through the public API or
company owner/admin endpoints. Run the operator CLI only from a controlled
Staging/Production environment with a separate `OPERATOR_DATABASE_URL`.
This URL must use `sslmode=verify-full` in deployed environments and connect
as the dedicated `vandal_operator` role.

The operator role is a non-superuser with `BYPASSRLS`, `NOINHERIT`, no
database/role creation or replication privileges, and no role memberships.
It receives SELECT only on `users.id` and `users.status`, UPDATE only on
`users.status` and `users.token_valid_after`, and SELECT only on
`operator_audit_events`. It has **no INSERT, UPDATE, or DELETE privilege**
on the operator audit table. A fixed-search-path `SECURITY DEFINER` trigger
owned by the migration role is the sole writer; it records the database
session identity and required reason context atomically with the status change.
The runtime application role cannot read or write this table.

Provision the role from a trusted database-administration session before
applying migration `0006_operator_account_lifecycle`:

```sql
CREATE ROLE vandal_operator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOINHERIT BYPASSRLS;
GRANT CONNECT ON DATABASE vandal TO vandal_operator;
GRANT USAGE ON SCHEMA public TO vandal_operator;
```

Set its password through the database provider's secret manager, not in SQL
history or source control. The migration clears prior table/column grants and
adds only the reviewed column-level and SELECT-only audit permissions.

Example:

```bash
APP_ENV=staging OPERATOR_DATABASE_URL='postgresql+psycopg://vandal_operator:...@db-host/vandal?sslmode=verify-full' \
python -m app.admin.manage_account \
  --user-id 'EXACT-USER-UUID' \
  --action disable \
  --reason-code security_review \
  --reason 'Access temporarily suspended after security review'
```

The command requires the exact action and UUID confirmation. It locks the user
row before choosing the transition timestamp, then sets a transaction-local
reason context. The database trigger requires that context, advances the token
cutoff, and writes the append-only operator audit event in the same transaction.
Direct status changes without the trusted role and reason are rejected by
PostgreSQL. Re-enable uses `--action enable` and creates another event.

Disabling an account blocks API access on subsequent requests and invalidates
all access tokens issued before the status change. Separately revoke the user's
identity-provider sessions and refresh tokens in the provider's admin console:
this CLI does not revoke external IdP sessions. After re-enabling, the user
must authenticate again and receive a fresh access token. Never put the operator
credential in `DATABASE_URL`, `MIGRATION_DATABASE_URL`,
`BOOTSTRAP_DATABASE_URL`, application environment variables, source control,
or chat. Record only a non-sensitive reason code and short operational note.


## Company knowledge prerequisites

Migration `0007_company_knowledge` requires the PostgreSQL `vector` extension to be installed by a trusted DBA before migrations run. The API/migration roles are not granted database-wide CREATE or superuser privileges for extension installation. CI uses the `pgvector/pgvector:pg16` service image and creates the extension with its administrative test role. The migration creates forced-RLS `knowledge_documents` and `knowledge_chunks` tables, a cosine HNSW index, and narrowly grants the runtime role SELECT/INSERT. Do not manually disable RLS or broaden these grants.
