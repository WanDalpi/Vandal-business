# Post-quantum cryptography readiness assessment

**Status:** architecture assessment only; no post-quantum cryptography is enabled.
**Assessment scope:** repository code and configuration visible on this branch, not deployed infrastructure, hosting, identity-provider settings, or live network traffic.
**Decision:** preserve the existing authenticated security baseline and prepare controlled migration seams. Do not claim that VANDAL is quantum-safe.
**Baseline validation:** the rebased parent security chain passed GitHub Actions run 611 on 2026-12-25: PostgreSQL 16 migration upgrade/downgrade/upgrade, Redis 7 live concurrency/expiry-repair test, and 104 unit/integration tests. This validates the repository baseline, not a deployed PQC configuration.

## Executive summary

VANDAL currently depends on classical public-key cryptography for OIDC access-token verification. The API pins JWT verification to RS256 and obtains signing keys from an HTTPS JWKS endpoint. The actual TLS implementations and cipher suites used by the identity provider, hosting edge, database provider, Redis service, and outbound API clients are outside this repository's control and have not been verified.

The repository does not currently implement application-level encryption of stored business data, custom key exchange, custom digital-signature formats, or a post-quantum cryptography library. Invitation bearer tokens are stored as SHA-256 digests; this is a one-way token-verifier design, not public-key encryption.

No PQC dependency, experimental algorithm, alternate token format, or custom cryptographic protocol should be introduced as part of this assessment.

## Findings

| Area | Observed implementation | PQC implication / action |
|---|---|---|
| OIDC JWT signatures | `app/security/oidc.py` pins `RS256`; keys are obtained from trusted HTTPS JWKS. | RSA signatures are not post-quantum. Keep strict algorithm pinning; plan a provider-supported, interoperable transition only after the IdP supports it. |
| OIDC transport | Issuer and JWKS URLs must use HTTPS. | HTTPS alone does not prove post-quantum TLS. TLS termination and negotiated groups/ciphers must be verified at the deployed edge and IdP. |
| Database transport | PR #17 validates PostgreSQL/psycopg URLs and requires `sslmode=verify-full` in Staging/Production for application sessions, Alembic migrations, and the trusted operator CLI. | This enforces certificate-chain and hostname verification policy at the application boundary; actual handshakes, provider CA trust, and negotiated TLS/PQ properties still require live Staging evidence. |
| Redis transport | PR #17 requires `rediss://` in Staging/Production and explicitly enables required certificate and hostname verification in redis-py. | Provider-specific CA trust and actual negotiated TLS/PQ properties still require live Staging evidence. |
| Invitation tokens | Random one-time token; only SHA-256 digest is persisted. | This is not an RSA/ECC public-key dependency. Keep high-entropy random tokens and digest-only storage; do not replace with bespoke cryptography. |
| Passwords / local user passwords | No local password authentication or password-hash implementation found in the inspected application paths. | Reassess if local passwords are introduced; prefer managed OIDC. |
| Stored business data | PostgreSQL persistence is present; no application-level field encryption/key-management layer was found in the inspected models and DB session code. | Determine data classification, provider encryption-at-rest guarantees, key ownership, backup encryption, and key rotation before staging. |
| Application dependencies | `PyJWT[crypto]` is used for JWT verification; no PQC dependency is declared in `requirements.txt`. | Do not add experimental PQC packages until a concrete protocol, supported provider, maintenance posture, and interoperability tests are selected. |
| OpenAI/API calls | SDK-based outbound calls; no custom transport crypto found in inspected application code. | TLS and any future hybrid-PQC support depend on the SDK runtime and service endpoints; verify at deployment time. |

## Standards and intended roles

Use finalized NIST standards as the target vocabulary:

- **FIPS 203 — ML-KEM:** post-quantum key encapsulation for establishing shared secrets. It is not a drop-in replacement for JWT signatures.
- **FIPS 204 — ML-DSA:** post-quantum digital signatures. Potential future signing/verification option only when the identity-provider and OIDC ecosystem provide interoperable support.
- **FIPS 205 — SLH-DSA:** hash-based post-quantum signatures; an alternative signature family, not a direct substitute to enable without ecosystem support.

Official standards:
- https://csrc.nist.gov/pubs/fips/203/final
- https://csrc.nist.gov/pubs/fips/204/final
- https://csrc.nist.gov/pubs/fips/205/final

For transport, prefer standards-based hybrid post-quantum TLS negotiated by maintained TLS implementations at the edge and service providers. Do not implement key exchange inside FastAPI.

## Threat model and priorities

The most relevant near-term concern is **harvest now, decrypt later**: an attacker records encrypted traffic today and attempts to decrypt it if a capable quantum computer becomes available in the future. Prioritize information with a long confidentiality lifetime, such as sensitive customer records, employee data, legal/financial documents, and backups.

The risk depends on the data's required secrecy lifetime, exposure, and the actual cryptographic path. It does not mean that current traffic or stored data can presently be decrypted by an available quantum computer.

## Migration plan

### Phase 0 — inventory and evidence (this document)
- Keep the existing RS256 verifier pinned; reject unsupported algorithms, missing/invalid key IDs, external key references (`jku`, `jwk`, `x5u`), unsupported critical headers, oversized tokens, and invalid subject identifiers before trusting claims.
- Record every cryptographic dependency and external TLS boundary.
- Obtain deployment/provider evidence for TLS versions, cipher suites, key exchange groups, certificate/signature algorithms, and encryption-at-rest.
- Classify data by confidentiality lifetime and identify backups/exports.

### Phase 1 — secure transport baseline
- Application-side guardrails now require PostgreSQL `sslmode=verify-full` and Redis `rediss://` with certificate/hostname verification in Staging/Production (PR #17).
- Configure and verify TLS for public ingress and outbound service connections at their respective provider/runtime boundaries.
- Prefer provider-supported hybrid post-quantum TLS where available and operationally supported.
- Capture negotiated TLS parameters in controlled staging tests; do not infer PQC from an HTTPS URL or from a TLS-enforcing connection URL.
- Keep classical fallback only according to a documented compatibility policy and monitor downgrade behavior where the provider exposes it.

### Phase 2 — cryptographic agility
- Centralize algorithm policy and key metadata at the integration boundary rather than scattering algorithm choices through business logic.
- Version key identifiers and signing/encryption formats; define rotation, overlap, rollback, and incident-recovery procedures.
- Add compatibility tests using provider-issued test keys/tokens before changing accepted algorithms. Current OIDC header-hardening tests remain RS256-only and do not claim ML-DSA compatibility.
- Never let an untrusted JWT header choose the verifier's allowed algorithm set.

### Phase 3 — identity and signatures
- Ask the selected IdP for its supported PQC/hybrid roadmap and documented OIDC interoperability.
- Adopt ML-DSA only when the IdP, JWKS publication, verifier libraries, and all clients support the same interoperable profile.
- Maintain a controlled migration window with explicit key IDs and test vectors. Do not invent a private JWT `alg` value or custom token profile.

### Phase 4 — data and key management
- Decide whether provider-managed encryption at rest is sufficient for each data class or whether envelope encryption is required.
- If application-level encryption is needed, use a maintained KMS/HSM-backed envelope-encryption design, versioned data-encryption keys, and tested recovery/rotation.
- Encrypt backups and exports; test restoration with rotated keys.
- Do not store long-lived private keys in source control, application images, or ordinary environment files.

## Explicit non-goals

- No "quantum encryption" claim or certification.
- No custom cryptographic algorithm or protocol.
- No experimental liboqs/Open Quantum Safe dependency in the production requirements.
- No replacement of RS256 before a real IdP and verifier interoperability test exists.
- No weakening of JWT algorithm pinning or acceptance of unverified token headers.
- No deployment, cloud-resource provisioning, key generation for production, or secret changes in this assessment.

## Acceptance criteria before claiming PQ readiness

1. A deployment-specific cryptographic inventory exists, including ingress, IdP, database, Redis, backups, and external API calls.
2. TLS evidence demonstrates the negotiated key exchange and signature properties on each relevant connection.
3. Data classes and confidentiality lifetimes are documented.
4. Provider-supported hybrid/PQC transport has compatibility, downgrade, latency, and failure-mode tests.
5. OIDC signature migration is tested end-to-end with the chosen IdP, JWKS, verifier library, and clients.
6. Key rotation, rollback, backup restoration, and incident procedures are exercised.
7. Security review confirms that all claims match observed deployment behavior.

**Current conclusion:** VANDAL has a classical cryptographic baseline with a clear migration path, but it is not post-quantum secure today. This assessment is repository-level only; external infrastructure remains unverified.
