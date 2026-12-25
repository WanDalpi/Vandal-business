# Product and Engineering Roadmap

This roadmap describes priorities, not delivery promises. Dates and commercial milestones should be added only after scope, owners and dependencies are agreed.

## 1. Stabilize the core

**Goal:** make the existing authenticated draft workflow predictable and testable.

- Keep the integrated PostgreSQL end-to-end suite green on the exact stacked candidate commit (latest diagnostic snapshot: 254 passed).
- Preserve the exact CI commit and test evidence while the stacked pull requests are reviewed; rerun after any rebase or code change.
- Confirm API contracts, error handling and human-review behavior.
- Keep the default branch and stacked pull-request chain understandable.

**Exit evidence:** reproducible green checks for the agreed baseline and a clear known-limitations register.

## 2. Complete secure company knowledge workflows

**Goal:** let authorized teams maintain business information that can safely inform drafts.

- Company-scoped knowledge ingestion and retrieval.
- Relevance thresholds and abstention when evidence is weak.
- Document lifecycle, immutable versions and safe restoration.
- Secure uploads with validation, malware scanning and private storage.
- Source provenance and human review of derived business facts.

**Exit evidence:** tenant-isolation tests, ingestion security tests, traceable sources and review controls.

## 3. Complete team and conversation operations

**Goal:** support real team workflows without losing accountability.

- Role-aware access for owners, administrators and employees.
- Conversation history and bounded context.
- Reviewed summaries and company memory.
- Retention, deletion and expiry-purge workflows.
- Audited administrative account and membership operations.

**Exit evidence:** authorization tests, deletion verification, retention evidence and operational runbooks.

## 4. Establish isolated staging

**Goal:** validate the service without production data.

- Dedicated non-production identity-provider tenant.
- Isolated PostgreSQL and Redis services.
- Separate secrets and least-privilege roles.
- Reproducible migrations and deployment configuration.
- Monitoring, backups and restore drills.
- Security and failure-mode tests.

**Exit evidence:** a repeatable staging deployment using synthetic data, with documented rollback and recovery.

## 5. Validate the market with design partners

**Goal:** test whether the workflow solves a frequent, valuable problem.

- Interview a narrow set of multilingual small businesses in Berlin/DACH.
- Map one high-frequency workflow before expanding scope.
- Measure time-to-draft, review/edit rate, factual correction rate and repeat usage.
- Test language quality with native or qualified reviewers.
- Validate willingness to pay and onboarding effort.

**Exit evidence:** documented pilot outcomes and evidence-backed pricing hypotheses—not vanity metrics.

## 6. Prepare commercial readiness

**Goal:** support customers reliably and responsibly.

- Data protection and customer terms reviewed for the intended use.
- Clear data retention, deletion and export behavior.
- Support, incident response and service monitoring.
- Transparent plan limits and cost model.
- Repeatable onboarding and customer administration.

**Exit evidence:** operational readiness review and explicit release approval.

## Non-goals for the immediate phase

- Broad marketing campaigns before product validation.
- Autonomous customer messaging or unapproved external actions.
- Claims of production readiness before staging evidence.
- Expanding to many verticals before one workflow is proven.
