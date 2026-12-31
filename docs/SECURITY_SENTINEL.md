# VANDAL Security Sentinel

## Purpose

The Security Sentinel continuously checks the dependency manifests used by VANDAL.
It is a detection and reporting control, not an autonomous production operator.

## Automated checks

- GitHub CodeQL analyzes supported Python and JavaScript/TypeScript code on pushes,
  pull requests, and its scheduled scan.
- Dependabot checks Python and GitHub Actions dependencies weekly and can open
  proposed update pull requests.
- The Security Sentinel runs `pip-audit` against the application/development
  dependency graph and the separate Auth0 bridge dependency graph. It runs on
  pull requests, selected pushes, a daily schedule, and manual dispatch.
- The existing test workflow also runs dependency audits and application tests.

## Response policy

1. Treat every dependency alert or scanner finding as an investigation item.
2. Confirm the affected package, version range, advisory, exploitability, and
   whether the vulnerable code path is used by VANDAL.
3. Prepare a small, isolated pull request with the smallest safe version change.
4. Run dependency audits, CodeQL, unit/integration tests, and relevant staging
   validation before proposing merge.
5. Keep the change unmerged until required checks pass and an authorized human
   approves it.

## Safety boundaries

- Never auto-merge dependency updates.
- Never deploy a security patch directly to production.
- Never grant a workflow write access to repository contents, secrets, or
  deployment environments unless a separately reviewed workflow requires it.
- Never print credentials, tokens, connection strings, or secret values in logs.
- Do not interpret a clean scan as proof that the application is secure.

## What "self-improving" means here

The Sentinel can automatically detect, report, and test proposed fixes. It does
not train itself from GitHub updates, blindly trust upstream changes, or modify
its own production code. Human review remains the release gate.
