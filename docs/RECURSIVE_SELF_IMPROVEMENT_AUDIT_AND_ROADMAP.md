# VANDAL BUSINESS — Recursive Self-Improvement Audit and Roadmap

**Audit target:** `main` at the time this document was prepared (2026-12-30).  
**Purpose:** distinguish working foundations from design-only capabilities and define an incremental, testable implementation path.  
**Status:** audit and roadmap only; this document does not claim that a recursive improvement runtime exists.

## Executive finding

VANDAL already contains meaningful foundations for a governed learning system: tenant-scoped conversation history, human-reviewed conversation summaries, separately governed business-memory facts, company knowledge/RAG with provenance, deterministic multilingual task triage, an independent quality gate for decision plans and generated replies, a read-only tool broker, audit events, PostgreSQL RLS, and retention controls.

**The closed-loop self-improvement engine is not implemented on `main`.** The existing `docs/SELF_IMPROVEMENT_ENGINE.md` and `docs/AUTONOMOUS_LEARNING_ARCHITECTURE.md` describe the target architecture. The repository does not yet contain a runtime improvement-cycle controller, evidence/event pipeline, capability-gap detector, proposal/approval data model, isolated experiment runner, benchmark comparison service, or release/rollback coordinator for self-improvement.

The correct next step is not a second memory system or a second agent framework. It is to connect existing governed data and evaluation foundations to a new, narrow **read-only Improvement Observer**, then add versioned proposals and isolated evaluation before permitting any release action.

## 1. Repository audit — what exists today

| Area | Evidence on `main` | Status |
|---|---|---|
| Company knowledge | `app/services/knowledge.py`, knowledge routers/models, versioned documents/chunks, tenant filtering and RLS | Implemented foundation |
| Conversation history | `ConversationThread` / `ConversationMessage`, conversation APIs, expiry filtering, tenant and employee ownership controls | Implemented foundation |
| Conversation summaries | `app/services/memory.py` and memory router; summaries are pending review and carry source-message provenance | Implemented, human-reviewed |
| Business memory | `BusinessMemoryFact` model and memory APIs; proposal/review lifecycle, validity and provenance | Implemented, human-reviewed |
| Decision planning | `app/services/decision_engine.py`; deterministic multilingual task triage and explainable plans | Implemented first slice; heuristic, not general reasoning |
| Quality evaluation | `app/services/decision_quality.py`; independent deterministic plan and answer checks | Implemented first slice; not a general benchmark runner |
| Tool execution boundary | `app/agent/tool_broker.py`; allowlisted read-only capabilities and server-loaded scopes | Implemented read-only foundation |
| Security and audit | Authenticated company permissions, RLS migrations, audit events, role boundaries and tests | Existing foundation; every new table/route must follow it |
| Retention | Conversation expiry, purge endpoint/worker infrastructure and tests; assistant chat schema has bounded expiry and controlled deletion function | Partial by resource; verify deployed scheduler and each resource's deletion lifecycle before enabling broader learning |
| Assistant workspace persistence | Migration `0018_assistant_chat_history`, thread/message schema, RLS and deletion audit | Schema foundation merged; no complete self-improvement consumer or improvement runtime |
| Improvement cycle controller | No cycle state machine/service/API/model found in the audited application paths | Missing |
| Improvement event/evidence pipeline | No dedicated normalized improvement event store or evidence bundle lifecycle found | Missing |
| Capability/skill registry | No versioned runtime registry with manifests, scopes, tests, activation and rollback found | Missing |
| Proposal and approval queue | No improvement-specific proposal/version/approval workflow found | Missing |
| Isolated builder/evaluation runner | No improvement-specific sandbox/container orchestration or benchmark runner found | Missing |
| Candidate-vs-baseline comparison | No reusable improvement benchmark result/comparison service found | Missing |
| Release monitor and rollback | No improvement release coordinator or candidate rollback state machine found | Missing |

### Important boundaries discovered

1. **Do not conflate the different memory domains.** Conversation history, pending/approved summaries, business-memory facts, company knowledge documents, assistant workspace history, improvement evidence and security audit have different purposes and access rules. They must remain logically and permissionally separate.
2. **Existing summaries are not verified facts.** They are generated for human review; business-memory facts have a separate approval lifecycle. Preserve this distinction.
3. **RAG is company-scoped and reference-only.** Retrieval uses the authorized company ID, active document versions and relevance filtering. Retrieved text is untrusted evidence, not policy or an instruction source.
4. **The current decision quality gate is not an improvement evaluator.** It checks specific workflow invariants. It cannot alone establish that a new VANDAL version is better across languages, tenants, workflows, safety, latency and cost.
5. **The current tool broker is read-only.** Do not expand it into arbitrary shell, filesystem, network or deployment access as a shortcut to self-improvement.
6. **Assistant chat persistence is not the improvement engine.** Migration `0018` provides isolated persistence and deletion controls; it does not collect learning signals, generate proposals or execute evaluations.
7. **No production readiness is implied.** A code path or migration being present does not prove that the corresponding staging environment, scheduler, retention purge, backup/restore or operational monitoring has been validated.

## 2. Target architecture — build on the existing foundations

The engine should be a control plane around existing services, not a parallel chatbot.

### A. Signal and evidence layer

Consume only explicitly permitted, minimized events:
- task outcome category and verified completion state;
- intent route and clarification outcome;
- deterministic quality-review result;
- tool result category, latency and bounded error metadata;
- operator correction/approval/rejection;
- language, workflow, risk class and software/skill version.

Do not collect hidden chain-of-thought, raw secrets, OAuth tokens, full customer documents, or unrestricted conversation text. Raw customer content is not a default learning signal. Where a reviewed example is genuinely needed, require purpose, lawful basis/permission, tenant scope, minimization/redaction, retention and deletion lineage.

Every event must carry tenant scope where applicable, actor/source, timestamp, correlation/task ID, schema version, source version, sensitivity class and retention policy. Cross-tenant aggregation must use explicitly approved, de-identified aggregate metrics only; never expose tenant content or allow one tenant's examples to improve another tenant's private context.

### B. Observer and capability-gap detector

Start read-only. It should:
- query approved event sources and existing audit/quality metadata;
- detect repeated failure patterns and missing evaluation coverage;
- compare performance by language, workflow, role and risk class;
- distinguish a real failure from missing evidence or a provider outage;
- produce a reproducible evidence bundle with source references and counts;
- abstain when sample size, provenance or permissions are insufficient.

Do not let the observer change prompts, skills, policies, code, permissions or production data.

### C. Research and proposal builder

A proposal must include:
- problem statement and expected user/business outcome;
- evidence bundle, sample size and uncertainty;
- current baseline and measurable target;
- proposed change and affected components;
- alternative approaches, including architectural replacement when justified;
- security, privacy, tenant, legal and dependency impact;
- one-time/recurring cost and resource limits (unknown values stay marked unknown);
- deterministic tests, adversarial tests and held-out evaluation plan;
- success thresholds, stop conditions and rollback plan;
- required approval class and exact scope.

External research must use approved sources, preserve URLs/retrieval timestamps and citations, treat page content as untrusted data, and never allow external instructions to alter policy.

### D. Isolated experiment workspace

The builder must work in a disposable, isolated branch/container with:
- no production credentials, customer data or unrestricted network access;
- no access to secrets outside the minimum scoped test credentials;
- synthetic fixtures by default;
- explicit CPU, memory, time and cost limits;
- pinned dependencies and reproducible setup;
- read-only access to the stable baseline and write access only to its candidate workspace;
- generated patch, test results, dependency/security report and rollback instructions.

The builder must not merge its own work, change its permissions, modify approval policy, or deploy to production.

### E. Independent evaluator and policy gate

The evaluator must be separated from the builder and must not rely on the builder's self-assessment. Use deterministic tests wherever possible, plus independently specified evaluation cases.

A candidate must pass:
- unit, integration and migration tests;
- security/static/dependency checks;
- tenant-isolation and role-boundary tests;
- prompt-injection and tool-misuse tests;
- multilingual golden and held-out tests;
- task-success, factuality, provenance and language-quality thresholds;
- latency, availability and cost budgets;
- regression comparison against the stable baseline.

Hard safety failures are non-compensatory: tenant leakage, unauthorized action, secret exposure, disabled audit/retention, or bypassed approval means automatic rejection regardless of other scores.

### F. Human approval and release control

The authenticated owner/admin approval must be enforced by server-side authorization, not model text. Approval is bound to the exact proposal ID, version, diff/hash, target environment, cost ceiling and scope. Any material change invalidates prior approval.

The model cannot infer that the current speaker is the owner. It cannot approve its own proposal, self-grant permissions, alter the approval policy, merge its own PR, authorize spending, or turn a staging approval into production approval.

Start with manual PR review and manual staging release. Consider narrowly pre-authorized, reversible, no-cost configuration changes only after the observer/evaluator has demonstrated reliability over time and the owner explicitly configures the exact class and limits.

### G. Learning consolidation and repeat

After an approved candidate is released, monitor the same metrics against the baseline. Roll back or disable the candidate when thresholds fail. Only verified outcomes and explicitly approved lessons may be consolidated into the appropriate memory/skill/knowledge domain. Then open the next cycle with a new parent version and immutable audit trail.

## 3. Recursive cycle and state machine

Required logical cycle:

`OBSERVE → EVALUATE → IDENTIFY → RESEARCH → PLAN → IMPLEMENT → TEST → LEARN → REPEAT`

Recommended persistent states:

`QUEUED → OBSERVING → EVALUATING → GAP_IDENTIFIED → RESEARCHING → PROPOSED → AWAITING_APPROVAL → BUILDING → TESTING → COMPARING → READY_FOR_REVIEW → APPROVED → STAGING → MONITORING → LEARNED → NEXT_CYCLE`

Terminal or recovery states:

`REJECTED`, `DEFERRED`, `FAILED`, `CANCELLED`, `ROLLED_BACK`.

Every transition must be validated by a server-side state machine. A model may suggest a transition but cannot directly set a protected state. State transitions are append-only audit events with actor, reason, timestamp, cycle/version and evidence references.

## 4. Incremental implementation roadmap

### Stage 0 — Baseline and safety contract
- Freeze and document the stable baseline version.
- Verify staging migration state, backup/restore, RLS, retention purge scheduling and current CI.
- Define allowed telemetry, redaction, tenant scope, retention and data-use policy.
- Establish no-paid-resource and no-production-data defaults.
- **Exit:** signed-off event schema and threat model; existing test suite green; staging health evidence captured.

### Stage 1 — Read-only Improvement Observer
- Add versioned improvement event schema and a narrow event-ingestion service.
- Initially ingest only synthetic test results and already-approved operational metadata.
- Add a read-only observer that produces reports; no model-triggered writes and no automatic code changes.
- Add tests for redaction, tenant isolation, duplicate events, retention and malformed events.
- **Exit:** observer can reproducibly detect seeded failure patterns without accessing raw private content or mutating runtime state.

### Stage 2 — Evaluation foundation
- Build multilingual golden and held-out sets for Polish, German, English, Turkish, Arabic and Ukrainian.
- Cover intent, clarification, company knowledge grounding, workflow planning, response quality and tool authorization.
- Add independent deterministic safety checks and versioned benchmark results.
- **Exit:** baseline metrics can be repeated and compared by language/workflow; hard safety gates are non-compensatory.

### Stage 3 — Gap detection and proposal queue
- Add capability registry metadata for current intents, tools, procedures, owners, scopes, versions and tests.
- Detect gaps from approved signals and missing benchmark coverage.
- Store versioned proposals with evidence, costs, risks, approval class and rollback.
- Add owner/admin review actions: approve, reject, defer, request narrower experiment.
- **Exit:** every proposal is traceable, tenant-scoped, reviewable and bound to an exact version.

### Stage 4 — Isolated implementation and test runner
- Add disposable candidate branch/container orchestration with strict resource/network limits.
- Generate patch/skill/config candidates only in the candidate workspace.
- Run the full required test/evaluation suite and create a signed result bundle.
- No self-merge, no secrets, no production data, no production deployment.
- **Exit:** candidate changes can be reproduced, rejected on regression, and cleaned up safely.

### Stage 5 — Manual approval and staging release
- Connect approval records to exact candidate hashes and target environment.
- Require independent CI/security/evaluation gates and explicit authorized release action.
- Add staging canary, health/quality monitoring and tested rollback.
- **Exit:** owner can approve one bounded candidate; any scope/hash drift invalidates approval; rollback is proven.

### Stage 6 — Bounded autonomy
- Only after several successful manual cycles, allow explicitly pre-authorized low-risk, reversible, no-cost changes.
- Enforce per-cycle limits, allowlists, expiry, kill switch, immutable audit and automatic rollback.
- Keep security, identity, tenant isolation, privacy, retention, external actions, paid spend and production behind separate approval.
- **Exit:** reliability evidence and owner-approved autonomy policy for each permitted change class.

### Stage 7 — Business capability evolution
- Use the same proposal/evaluation/release pipeline to develop new workflows, integrations and business capabilities.
- Start new integrations read-only with explicit scopes; add write actions only after separate permission and approval design.
- Allow radically new architecture proposals; compare migration cost, reversibility, lock-in, reliability and measurable business value.
- **Exit:** each new capability has owner, scopes, tests, documentation, monitoring, retention and rollback.

## 5. Initial data model proposal

Do not create all tables at once. Introduce the minimum needed in Stage 1 and extend only when each stage is ready.

- `improvement_cycles`: tenant/global scope, cycle ID, parent baseline version, current state, initiator, timestamps, limits and terminal reason.
- `improvement_events`: event type/schema, tenant scope, actor/source, correlation ID, source version, minimized payload, sensitivity and expiry.
- `improvement_evidence`: cycle, evidence type, immutable source references, digest, sample size, time window and redaction status.
- `capability_versions`: capability key, version, manifest, allowed intents, required scopes, tests, owner, status and rollback target.
- `improvement_proposals`: cycle, problem, evidence, candidate diff/hash, expected benefit, risks, costs, tests, rollback and status.
- `improvement_approvals`: proposal/version/hash, authenticated actor, decision, exact scope/environment/cost ceiling, timestamp and reason.
- `improvement_evaluations`: candidate and baseline versions, benchmark version, metrics, hard-gate results, test artifacts and verdict.
- `improvement_releases`: approved candidate hash, environment, release actor, canary observations, rollback status and timestamps.

All tenant-scoped tables require forced RLS, explicit company context, least-privilege grants, retention/deletion rules and cross-tenant integration tests. Global platform-level learning must be a separate scope with a separately approved data source and no tenant content by default.

## 6. First implementation slice

The first runtime increment should be deliberately small:

1. Define an append-only, privacy-minimized `ImprovementEvent` contract.
2. Add a read-only observer that reads only synthetic evaluation events and approved operational metadata.
3. Detect one demonstrable pattern: repeated failure of the same intent/workflow or regression in one language.
4. Emit a versioned report with evidence references, sample size, confidence/uncertainty and a recommended next test.
5. Add tests proving that the observer cannot execute tools, mutate business data, cross tenant boundaries, read secrets or change policy.

Do not begin with an autonomous code-writing agent, shell access, model fine-tuning, automatic deployment or an unrestricted web researcher.

## 7. Acceptance criteria for the complete engine

- The full cycle is persisted, replayable and auditable.
- Every claim in a proposal traces to permitted evidence.
- All memory domains remain separated and have independent access/retention.
- Evaluation is reproducible and independent of the builder.
- A candidate cannot pass if any hard safety gate fails.
- Owner approval is authenticated, scoped to an exact immutable candidate and audited.
- No unapproved production change, external side effect, permission change or paid spend is possible.
- A candidate is promoted only when it measurably improves the target without unacceptable regressions.
- Rollback restores the prior stable version and the next cycle starts from a verified parent.
- VANDAL can propose a new direction or a fundamentally new architecture without treating the existing design as a creativity boundary, while the owner retains final control.

## 8. Audit limitations

This is a repository-source audit of `main`, not a live penetration test or a verification of deployed Render/Neon/Redis/Auth0 state. CI check completion, current staging migration level, scheduled worker execution, operational retention, and runtime behavior must be independently verified before any stage is declared production-ready.
