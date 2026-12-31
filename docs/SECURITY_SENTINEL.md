# VANDAL Security Sentinel

## Purpose

The Security Sentinel continuously checks the dependency manifests and repository history used by VANDAL. It is a detection and reporting control, not an autonomous production operator.

## Automated checks

- GitHub CodeQL analyzes supported Python and JavaScript/TypeScript code on pushes,
  pull requests, and its scheduled scan.
- Dependabot checks Python and GitHub Actions dependencies weekly and can open
  proposed update pull requests.
- The Security Sentinel runs `pip-audit` against the application/development
  dependency graph and the separate Auth0 bridge dependency graph.
- The Sentinel also runs TruffleHog against the checked-out Git history, scanning
  for verified credentials. The scanner action and scanner binary are pinned to
  explicit versions; the workflow has read-only repository permissions and does
  not persist checkout credentials.
- A static workflow-policy check validates explicit least-privilege permissions,
  rejects `pull_request_target`, requires external Actions to be pinned to full
  commit SHAs, and requires checkout steps to disable persisted Git credentials.
  CodeQL's narrowly scoped `security-events: write` permission is the only
  documented write-permission exception.
- Dependency and secret checks run on pull requests, selected pushes, a daily
  schedule, and manual dispatch.
- The existing test workflow also runs dependency audits and application tests.

## Response policy

1. Treat every dependency alert or scanner finding as an investigation item.
2. Confirm the affected package or credential type, advisory, validity,
   exploitability, and whether the affected code path is used by VANDAL.
3. If a credential is exposed, revoke/rotate it at its issuing provider first;
   removing it from the latest commit does not invalidate a leaked secret.
4. Prepare a small, isolated pull request with the smallest safe change. Never
   copy secret values into issues, pull request comments, logs, or chat.
5. Run dependency audits, secret scanning, CodeQL, unit/integration tests, and
   relevant staging validation before proposing merge.
6. Keep the change unmerged until required checks pass and an authorized human
   approves it.

## Safety boundaries

- Never auto-merge dependency updates.
- Never deploy a security patch directly to production.
- Never grant a workflow write access to repository contents, secrets, or
  deployment environments unless a separately reviewed workflow requires it.
- Never print credentials, tokens, connection strings, or secret values in logs.
- Do not interpret a clean scan as proof that the application is secure.
- The current TruffleHog step uses verified-only detection to reduce false
  positives; it does not guarantee detection of every secret or every secret
  type.

## What "self-improving" means here

The Sentinel can automatically detect, report, and test proposed fixes. It does
not train itself from GitHub updates, blindly trust upstream changes, or modify
its own production code. Human review remains the release gate.
