# VANDAL BUSINESS — project status

**Snapshot date:** 2026-12-28  
**Repository:** `WanDalpi/Vandal-business`  
**Default branch:** `main`  
**Current main commit:** `fba97d125bed5d084edbbbe564027c4cb7b083e8`

This document separates implemented repository capabilities, CI evidence, provisioned infrastructure and live acceptance evidence. A feature present in source code is not automatically a verified hosted feature.

## Executive status

VANDAL BUSINESS has a substantial secured backend and an initial same-origin web dashboard. Implemented foundations include OIDC authentication, server-managed company membership, PostgreSQL tenant isolation, company knowledge, multilingual draft generation, conversation/decision records, Google Workspace and Microsoft 365 connection flows, and a read-only connected-app agent.

The project is **not staging-accepted and not production-ready**. The latest observed Render deploy matches current `main`, and the public `/app` shell and `/` liveness endpoint responded after a transient restart. Authenticated flows, provider connectivity, live database/cache security checks, retention and recovery drills remain to be evidenced.

## Repository and merge state

Recent merged work on `main`:

| PR | Change | Result |
|---|---|---|
| #102 | Staging migration-role privilege validation, including nested role membership; TLS validation work | Merged |
| #103 | SQLAlchemy dependency update | Merged |
| #104 | Auth/session hardening, privacy and documentation corrections | Merged |
| #69 | GitHub Actions checkout update to v7.0.1 | Merged |
| #107 | Operator workspace UI, company knowledge and conversation views | Merged |
| #108 | Assistant question input limit fix | Merged |

The current main commit is `fba97d125bed5d084edbbbe564027c4cb7b083e8`.

### CI on current main

The latest observed push workflows for this exact commit completed successfully:

- Tests — success.
- CodeQL — success.
- Auth0 bridge container build (no push) — last observed success on the preceding main commit; not rerun on this snapshot.

These results validate the repository commit and CI environment only. They do not prove the live staging infrastructure or deployed service.

### Open dependency PRs

The following Dependabot branches have passing checks on their current heads, but their base is the preceding main commit (`e65c247e`) and they must be refreshed against the current main (`fba97d1`) before merge:

| PR | Dependency | Latest observed checks |
|---|---|---|
| #72 | actions/setup-python 7.1.0 | tests, CodeQL — success |
| #74 | pgvector 0.5.1 | tests, CodeQL — success |
| #75 | pytest 9.2.0 | tests, CodeQL — success |
| #76 | PyJWT 2.15.1 | tests, CodeQL, Auth0 bridge container — success |
| #77 | FastAPI 0.168.4 | tests, CodeQL — success |

They remain open. Review and merge each separately; do not treat successful checks as an automatic approval.

Other open PRs needing refresh/review before they can be considered current:

- #88 — OpenAI SDK and opt-in live API contract test. Its base is stale; tests and CodeQL pass on its head, but the opt-in live API contract job has not been demonstrated as passing.
- #23 — external/live infrastructure validation documentation; base is stale.
- #54 — investor-readiness documentation draft; base is stale and its claims must be reconciled with this status.
- #21 — repository documentation organization draft; base is stale.
- #106 — previous project-status documentation draft; based on the old main and its staging deployment statements are superseded by the latest live deploy.

Do not merge stale PR branches without updating them, reviewing the resulting diff and obtaining fresh required checks.

## Implemented product capabilities

Source-level capabilities currently present include:

- FastAPI backend and same-origin web app at `/app`.
- Auth0 SPA sign-in configuration path, company selector and connected-app management UI.
- OIDC token verification, server-managed owner/admin/employee roles and company-scoped authorization.
- PostgreSQL RLS, restricted runtime/migration/bootstrap/operator roles and append-only audit records.
- Redis-backed rate limiting and per-token revocation with fail-closed behavior for protected authentication.
- Company knowledge documents and versioning, tenant-scoped retrieval and pgvector-backed search.
- Conversation history, summaries, approved business-memory records and decision-run records.
- Multilingual structured reply drafts with missing-information and risk flags; every draft requires human approval and is not sent automatically.
- Google Workspace and Microsoft 365 OAuth connection foundations and a policy-enforced read-only tool broker.
- Bounded OpenAI Responses API orchestration for read-only connected-app retrieval.

Important limitations: the connected-app broker is read-only; provider-side session/grant revocation is not fully implemented; complete UI localization is unfinished; OCR, URL crawling, calendar actions, booking, payments and autonomous external actions are out of scope.

## Infrastructure state

### Render

- A staging web service exists in Frankfurt on the Free plan.
- Automatic deployment is disabled.
- The latest observed live deploy is `fba97d125bed5d084edbbbe564027c4cb7b083e8`, matching the current main commit and including the merged workspace UI (#107) and input-limit fix (#108).
- The first external fetch of `/`, `/app` and `/docs` returned HTTP 503 during an instance restart. After Render logs confirmed application startup completed, a fresh external fetch successfully returned the `/app` workspace page and `/` returned JSON `status: running`, `version: 0.4.0`. `/docs` returned an empty-content extraction (not a confirmed HTTP failure). The transient 503 recovered, but this verifies only the public page shell and liveness endpoint; authenticated UI flows and backend/provider readiness remain untested.
- This is evidence of the deployed commit only. Staging acceptance is still not claimed.

### Neon PostgreSQL

- A staging branch named `vandal-staging` and database `neondb` exist in the same Neon project as the branch named `production`; `vandal-staging` is a child of `production` (`init_source=parent-data`). This is not the target architecture of a separate staging project and must remain a release blocker until the isolation design is corrected or explicitly reviewed.
- Read-only catalog inspection found only the `neon_auth` schema (nine Neon Auth tables), no application tables and no applied Alembic revision. Estimated live row counts in the nine `neon_auth` tables were zero at the audit; no row contents were read. The application schema is therefore not provisioned yet.
- A dedicated migration role `vandal_migrator` is described by the staging setup, but its live privileges and TLS configuration still require verification.
- The intended transport policy is `sslmode=verify-full`.
- A recent live check observed TLS in use but did not reliably report the negotiated protocol/cipher. The latest role/TLS validation has not been rerun and evidenced against the current repository revision.
- Do not use `pg_stat_ssl.ssl=false` alone to conclude TLS is absent when the provider terminates TLS at its proxy; verify the client-side psycopg connection state and hostname/certificate validation.

### Upstash Redis

- A dedicated staging Redis endpoint exists and must be used through `rediss://`, not the REST endpoint.
- Live certificate/hostname validation, durability settings, eviction behavior, ACL scope and operational evidence remain acceptance gates.
- Do not weaken TLS or widen ACLs to make a diagnostic pass.

### Identity and connected providers

- Auth0 SPA and API configuration are represented in the repository.
- Google Workspace and Microsoft 365 connection flows are implemented in source.
- Real staging sign-in, consent, token refresh/logout, provider data retrieval and tenant isolation still require an evidenced end-to-end run using synthetic users and data.
- Removing local credentials does not by itself revoke provider-side grants or browser sessions.

### Retention

- The scheduled retention workflow exists and is configured for the GitHub Actions `staging` environment.
- It requires the dedicated `RETENTION_DATABASE_URL` secret in that environment.
- A prior worker run failed because that secret was not configured. Do not put the credential in Git, issues, logs or chat.
- The workflow has a manual dispatch trigger in YAML, but the currently available GitHub connector cannot dispatch it. A repository owner can configure the secret securely and start the workflow from GitHub Actions.
- Automatic deletion is not considered operationally verified until a successful run and audit evidence exist.

### Backup, restore and operations

Not yet evidenced as complete: isolated backup/restore drill, migration recovery drill, monitoring/alerts, secret rotation exercise, provider outage exercises and operational runbooks.

## Security and governance gaps

- Review main branch protection: PR requirement exists, but required approvals were previously observed as zero and review-thread resolution was not required. Recheck and strengthen through repository settings.
- Complete privacy policy, DPA and subprocessor disclosures before onboarding real business/customer data.
- Decide and add an explicit repository license only after the owner confirms the intended licensing model. Do not assume open-source status from README wording.
- Define provider-side OAuth grant/session revocation and required permissions as a separate reviewed design.
- Keep production credentials and data out of staging; staging must use synthetic tenants and data.

## Release gates — in order

1. Refresh and review open PRs; merge only after current-head CI and diff review.
2. Strengthen branch protection and required review controls.
3. Configure the dedicated retention-worker role and GitHub Environment secret securely; run and verify the retention workflow.
4. Re-run staging PostgreSQL TLS, database identity and role-membership checks on the latest code.
5. Verify Redis TLS, ACLs, persistence/durability and eviction behavior from provider evidence.
6. Run non-production Auth0/OIDC validation: token profile, JWKS rotation, login, logout, refresh and tenant membership.
7. Resolve the Neon staging-project isolation gap and provision the application schema only after reviewing the complete Alembic chain and role grants; then deploy a reviewed current commit to staging deliberately and verify the deployed SHA. Keep automatic deployment disabled.
8. Run two-tenant end-to-end journeys with synthetic data, including knowledge retrieval, connected-app read-only retrieval, draft approval boundary and audit records.
9. Exercise database/Redis outages, concurrency, migration recovery, backup restore, monitoring and alerts.
10. Complete privacy/legal documentation and operational runbooks; only then conduct a formal production-readiness review.

## Deployment and cost boundary

This status update does not deploy services, create resources, change provider settings, configure secrets or authorize spend. No production deployment is claimed. Keep paid infrastructure changes behind explicit owner approval.
