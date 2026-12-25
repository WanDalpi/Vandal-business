# Development Status

This page separates the default-branch baseline from work that is still in review. It is intended to prevent product, sales and investor materials from overstating implementation status.

## Status definitions

- **On default branch:** code or documentation is present on `main`; this does not by itself prove production readiness.
- **Open pull request:** proposed change under review; not part of the default-branch release.
- **Validated:** the relevant checks passed against the stated environment and commit. A unit-test pass is not equivalent to a production security review.
- **Production-ready:** requires staging evidence, operational controls and explicit release approval; no such claim is made here.

## Default-branch baseline

The root README describes the current baseline as:
- FastAPI request/response validation.
- OIDC JWT verification using RS256 and trusted JWKS, issuer/audience checks, RFC 9068 access-token profile and approved client-ID allowlist.
- Internal identity mapping by exact issuer/subject pair.
- Active account and company-membership authorization.
- Company-scoped profile access.
- Human-reviewed structured reply drafts; no autonomous message sending.

See the code and tests on `main` for the precise current implementation.

## Active development tracks observed in the repository

The repository has open pull requests for work including:
- company knowledge and retrieval-augmented draft grounding;
- relevance filtering and abstention when knowledge is weak;
- knowledge-document lifecycle, immutable versions and secure upload;
- conversation history, reviewed summaries, business memory and retention/deletion;
- OIDC/session hardening, account lifecycle, audit controls, PostgreSQL RLS and Redis-backed controls;
- isolated non-production identity-provider validation.

These are development tracks, not a blanket statement that every feature is complete. Pull requests are stacked and depend on earlier changes; their individual status and base branches matter.

## Current validation caveat

A full-stack diagnostic run on the active development stack reported **250 passed and 1 failed** in the PostgreSQL end-to-end suite. The failing test was the conversation deletion/expiry-purge workflow: a request received HTTP 503 with the message that token authorization was temporarily unavailable, where the test expected HTTP 200.

This means the combined stack is **not fully green** at that recorded run. The failure needs diagnosis and a fresh rerun after remediation. It must not be hidden by quoting only the passing test count.

PostgreSQL logs also show expected authorization-denial cases in negative security tests; those log entries alone are not proof of a defect. The specific failing 503 is the outstanding observed result.

## Release gates before a staging claim

- All required unit and integration tests pass on the exact candidate commit.
- PostgreSQL migrations upgrade and downgrade successfully in a disposable environment.
- Runtime, migration and operator database roles have reviewed least-privilege grants.
- RLS policies and transaction-local tenant context are tested against cross-tenant access and concurrency.
- OIDC configuration is verified against the dedicated non-production identity provider.
- Redis outage, timeout and concurrency behavior is tested.
- File ingestion, malware scanning, private storage and size limits are tested if included in the release.
- Secrets, TLS, backups, restore drills, monitoring and incident procedures are documented.
- A human reviewer approves the candidate release; no deployment is implied by a green CI run alone.

## How to update this page

When a pull request is merged or a validation run completes, update this register with:
- exact commit SHA;
- feature scope and pull request link;
- environment used;
- checks executed and results;
- known limitations;
- reviewer and date.

Do not mark a feature complete based only on an open PR description.
