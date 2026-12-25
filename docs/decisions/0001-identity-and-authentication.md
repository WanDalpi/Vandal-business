# ADR 0001: User identity and API authentication

- Status: Accepted for implementation
- Date: 2026-12-22
- Scope: Authentication foundation only; authorization and tenant isolation are separate milestones.

## Decision

VANDAL Business will use provider-neutral OpenID Connect (OIDC) for human user authentication. The application will act as an OIDC resource server and validate access tokens issued by a configured identity provider. We will not build or store user passwords in this application.

The identity provider must support:
- OpenID Connect discovery and JWKS signing-key publication.
- Multi-factor authentication (MFA), preferably phishing-resistant passkeys/WebAuthn.
- Account recovery, session revocation, and security-event visibility.
- A documented process for key rotation and incident response.
- Appropriate data-processing terms and hosting/data-residency options for the intended EU business market.

Initial provider decision: Auth0, using an EU-region tenant for the first deployment. Auth0 supports OIDC/OAuth 2.0, MFA including WebAuthn/passkeys, and B2B-oriented organization features. The application code remains provider-neutral and consumes standard OIDC issuer/audience/JWKS settings. Before production, verify the tenant's actual region/locality, execute the appropriate data-processing agreement, review subprocessors and international transfers, and confirm the selected plan's security and support features. Auth0's public-cloud sub-region is not necessarily user-selectable; do not claim a specific data-residency guarantee without checking the actual tenant and contract.

## Token validation requirements

The API must fail closed unless all required configuration is present. For every protected request it must:
1. Accept bearer access tokens only from the Authorization header.
2. Verify the JWT signature using keys obtained from the configured issuer's trusted JWKS endpoint.
3. Allow only explicitly configured asymmetric signing algorithms; never trust the token's `alg` header as policy.
4. Validate exact issuer, intended audience, expiration, and not-before claims when present/required.
5. Reject malformed tokens, unknown signing keys, invalid claims, and unsupported algorithms.
6. Avoid logging bearer tokens, raw authorization headers, or sensitive claims.
7. Return generic authentication errors without disclosing token-validation internals.

The issuer, audience, and JWKS URL are deployment-controlled settings, never request-controlled values. The JWKS URL must be copied from the trusted issuer's OIDC discovery document (`.well-known/openid-configuration`) and must use HTTPS. JWKS retrieval must use a trusted HTTPS identity-provider endpoint. Key rotation must work through the provider's JWKS publication and a bounded cache; stale or unknown keys must not silently bypass signature verification.

## Authentication is not authorization

A valid identity proves who authenticated; it does not prove which company they may access or what actions they may perform.

The following are explicitly out of scope for this authentication slice and must not be inferred from an authenticated token alone:
- Company membership and tenant selection.
- Roles, permissions, and administrative privileges.
- Access to company profiles, customer records, or employee data.
- Cross-tenant data isolation.

These controls will be implemented in a later authorization and multi-tenant data-access milestone. Until then, the application must not be represented as production-ready for multiple customers or sensitive company data.

## Migration and compatibility

The existing shared `X-Vandal-API-Key` is a prototype gate, not a user identity system. The migration must be deliberate:
- Add OIDC validation and tests on an isolated feature branch.
- Do not silently accept either credential type as an undocumented fallback.
- The OIDC implementation may be developed and tested on an isolated feature branch before production configuration exists; that branch is not authorization to deploy or switch production traffic.
- Do not remove the prototype gate from a production deployment until the deployment has a configured issuer/audience, a tested identity-provider application, and an explicit cutover plan.
- Never commit real issuer secrets, client secrets, signing keys, or access tokens.

## Security test requirements

Tests must cover at least:
- Missing bearer token.
- Malformed token.
- Invalid signature.
- Wrong issuer and wrong audience.
- Expired and not-yet-valid tokens.
- Unsupported or unsigned algorithms.
- Unknown key ID and JWKS retrieval failure.
- Missing security configuration (fail closed).
- Valid token accepted only when all required claims and signature checks pass.

Tests must not depend on a live identity provider or real credentials. JWKS retrieval and clock behavior should be controlled in tests.

## Operational requirements before production

- Require MFA for privileged accounts; prefer passkeys/WebAuthn where supported.
- Protect identity-provider administration with strong MFA and least privilege.
- Configure secure redirect URIs, exact allowed origins, and short-lived access tokens.
- Define refresh-token/session handling at the identity provider; do not invent a custom password or refresh-token system in this API.
- Store any confidential client credentials in a deployment secret manager.
- Monitor authentication failures without logging tokens or personal data unnecessarily.
- Document emergency account disablement, signing-key rotation, and provider outage procedures.
- Review GDPR roles, data-processing agreements, retention, and EU data-transfer implications before selecting a provider.

## Consequences

This approach delegates password security, MFA, account recovery, and identity lifecycle to a specialist provider while keeping the API's token-verification contract portable across OIDC providers. It reduces custom authentication code but does not remove the need for careful configuration, authorization, tenant isolation, operational controls, and independent security review.
