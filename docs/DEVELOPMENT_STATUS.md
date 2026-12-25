# Development Status

This page separates the default-branch baseline from work that is still in review. It is intended to prevent product, sales and investor materials from overstating implementation status.

## Status definitions

- **On default branch:** code or documentation is present on `main`; this does not by itself prove production readiness.
- **Open pull request:** proposed change under review; not part of the default-branch release.
- **Validated:** the relevant checks passed against the stated environment and exact commit. CI validation is not equivalent to a production security review.
- **Production-ready:** requires staging evidence, operational controls and explicit release approval; no such claim is made here.

## Default-branch baseline

The root README describes the current baseline as:
- FastAPI request/response validation.
- OIDC JWT verification using RS256 and trusted JWKS, issuer/audience checks, RFC 9068 access-token profile and approved client-ID allowlist.
- Internal identity mapping by exact issuer/subject pair.
- Active account and company-membership authorization.
- Company-scoped profile access.
- Human-reviewed structured reply drafts; no autonomous message sending.

See the code and tests on `main` for the precise current implementation. The capabilities below remain in open pull requests and are not part of the default-branch release.

## Current integrated development snapshot

The active stacked development chain is:
- #28–35: user RLS, transport/TLS guardrails, OIDC header hardening, token revocation and privileged-function ownership checks;
- #41 and related document work: knowledge-document lifecycle, versioning and secure upload;
- #49: upload request-body limits and fail-closed ClamAV response validation;
- #47: conversation history;
- #50: reviewed summaries and provenance-aware business memory;
- #52: bounded expiry purge and authorized physical deletion.

The latest integrated diagnostic snapshot is commit `7d31c38dffb05da96be4679d8d5d19b5ec983bc9` on temporary PR #53. GitHub Actions run #997 reported **254 passed in 8.48 seconds**; dependency audit reported no known vulnerabilities; CodeQL run #78 completed successfully and uploaded SARIF results. This is validation of the combined source tree in GitHub CI, not a release or a merge to `main`.

The earlier 250-passed/1-failed diagnostic result is superseded by this later green run. Its Redis authorization-lifecycle failure was traced to test cleanup across async event loops; the cleanup was added, and the final integrated run passed. Do not continue to describe that earlier failure as the current result.

Useful evidence:
- [Integrated full-stack test run #997](https://github.com/WanDalpi/Vandal-business/actions/runs/51845065417)
- [Integrated CodeQL run #78](https://github.com/WanDalpi/Vandal-business/actions/runs/51845065409)
- [Diagnostic PR #53](https://github.com/WanDalpi/Vandal-business/pull/53)

## Security and operational limitations still open

- Live Auth0 non-production validation has not yet been run. The manual workflow requires the dedicated `auth0-nonprod` GitHub Environment, four OIDC variables and two Auth0 client secrets. CI-generated RSA/JWKS tests do not replace a real provider-issued access-token test.
- TLS requirements are enforced by application configuration checks, but a real staging PostgreSQL/Redis TLS handshake has not yet been evidenced.
- ClamAV protocol behavior is covered by tests; a live scanner service has not yet been validated in staging.
- Expiry purge is exposed as a bounded on-demand operation. A scheduled worker still needs to invoke it regularly in a deployed environment.
- Backup and restore have not yet been demonstrated with an isolated environment and a measured recovery test.
- CodeQL completed and uploaded SARIF, but the open-alert list still needs explicit review; a successful scan is not proof of zero alerts.
- No independent penetration test, external security certification, production hosting or production customer data is claimed.

## Release gates before a staging claim

- All required unit and integration tests pass on the exact candidate commit.
- PostgreSQL migrations upgrade and downgrade successfully in a disposable environment.
- Runtime, migration and operator database roles have reviewed least-privilege grants.
- RLS policies and transaction-local tenant context are tested against cross-tenant access and concurrency.
- OIDC configuration is verified against the dedicated non-production identity provider.
- Redis outage, timeout and concurrency behavior is tested.
- File ingestion, malware scanning, private storage and size limits are tested if included in the release.
- Secrets, real TLS, backups, restore drills, monitoring and incident procedures are demonstrated.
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
