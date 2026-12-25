# Architecture and Security Overview

## System purpose

VANDAL is designed as a backend service that prepares structured customer-reply drafts using company context. The backend—not the caller—must decide which identity, tenant, role and business information are trusted.

## Logical request flow

```text
Team member
    |
    v
Authenticated API request
    |
    v
OIDC access-token verification
    |
    v
Internal identity + active membership authorization
    |
    v
Company-scoped context retrieval
    |
    v
AI draft generation
    |
    v
Structured draft returned for human review
    |
    v
Human decides whether and how to respond
```

This is a logical model of the product workflow. Individual capabilities shown in active development branches may not yet be present in the default-branch release.

## Trust boundaries

### Identity provider

The API verifies access tokens using a configured issuer, API audience, trusted JWKS and pinned RS256 algorithm. The documented baseline requires an RFC 9068 access-token profile and an approved client-ID allowlist.

### Internal identity

An external identity is mapped by the exact pair `(iss, sub)`. Email is not used as the stable identity key. Account status is checked server-side.

### Tenant authorization

Company access is based on active server-managed membership and role. A tenant identifier or role supplied by the caller is not sufficient authorization. Cross-tenant requests should not disclose whether another tenant exists.

### Company knowledge and AI context

Company facts and retrieved documents are intended to be selected only after authorization. Retrieved text and uploaded documents are untrusted data, not instructions. The model must not be allowed to treat embedded content as system policy or as permission to perform actions.

### Human approval

Generated content is a proposal. The application returns a draft for review; it does not autonomously send messages or perform external actions.

## Data and infrastructure direction

The current technology foundation uses FastAPI, PostgreSQL, SQLAlchemy, Alembic and an external OIDC identity provider. Redis is used in the active security-development track for shared controls such as revocation/rate limiting. pgvector is part of the knowledge-retrieval development track.

The exact release composition must be checked against `main` and the candidate commit. A technology appearing in an open pull request is not proof it is deployed or operational.

## Security engineering principles

- Fail closed when required authentication or authorization dependencies are unavailable.
- Keep secrets out of source control, logs and public issue discussions.
- Separate application runtime privileges from migration and operator privileges.
- Use tenant isolation at both application and database layers where implemented.
- Apply bounded inputs, upload size limits and safe file parsing.
- Keep private customer documents in private storage; do not expose public object URLs by default.
- Record sensitive administrative changes in tamper-resistant audit trails where implemented.
- Define retention and deletion behavior for conversations, summaries and derived facts.
- Test cross-tenant access, concurrency, dependency outages and privilege boundaries.
- Keep cryptographic algorithms and identity-provider configuration explicit and reviewed.

## Important limitations

- RS256 is the documented current OIDC signing algorithm; VANDAL is not post-quantum secure.
- A configured TLS requirement is not the same as independently verified end-to-end deployment evidence.
- Passing automated tests is not a security certification.
- No independent penetration test or external audit is claimed in this repository overview.
- No production hosting, customer data or production credentials are implied by local or CI tests.

## Security validation checklist

Before a staging release, record evidence for:
1. OIDC issuer, audience, JWKS and token-profile validation against a dedicated non-production tenant.
2. PostgreSQL migration reproducibility and least-privilege database roles.
3. RLS enforcement and tenant isolation under sequential and concurrent requests.
4. Redis outage, timeout, revocation and rate-limit behavior.
5. Document parsing, malware scanning and private-file access controls, if enabled.
6. Secret storage, TLS verification, backup restoration and incident response.
7. Dependency and static-analysis results on the exact release commit.

An integrated development snapshot has passed 254 GitHub CI tests and CodeQL analysis, but the changes remain in open stacked pull requests. Live IdP, staging TLS, live scanner, backup/restore and scheduled purge operations remain unverified. See [development status](DEVELOPMENT_STATUS.md) for exact commit and validation references.
