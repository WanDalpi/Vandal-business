# VANDAL AUTONOMOUS LEARNING & DEVELOPMENT ARCHITECTURE

## Purpose

VANDAL should become a continuously improving business AI system that learns from permitted experience, builds durable knowledge, identifies capability gaps, researches solutions, develops and evaluates improvements, and safely incorporates verified results.

This is broader than a chatbot memory feature or a code self-improvement loop. It combines:
- persistent, governed learning from experience;
- retrieval and knowledge acquisition;
- skill and workflow development;
- software self-maintenance and proposed self-extension;
- evaluation of whether a change genuinely improves performance.

This document defines a target architecture. It does not claim these capabilities are already implemented.

## Important technical distinction

VANDAL must not describe ordinary inference-time memory as model-weight training.

There are three separate mechanisms:

1. **Contextual learning:** retrieve approved memories, facts, procedures, examples and prior outcomes at runtime. The foundation model's weights do not change.
2. **System learning:** improve prompts, policies, routing, tools, workflows, tests, knowledge indexes and application code through versioned changes and evaluation.
3. **Model adaptation:** optionally fine-tune or replace a model using a lawful, consented, curated dataset and a separately evaluated model release. This is a distinct, costed and approval-gated process.

The system should deliver meaningful continuous improvement through the first two mechanisms before considering model fine-tuning. Fine-tuning is not a shortcut around memory, retrieval, evaluation or governance.

## Learning lifecycle

The long-running learning loop is:

1. **Experience capture** — record permitted outcomes, explicit corrections, task completion signals, failures and operator feedback.
2. **Privacy and scope filtering** — classify source, tenant, sensitivity, consent/legal basis, retention and permitted reuse.
3. **Knowledge extraction** — turn eligible evidence into candidate facts, procedures, examples, failure patterns or skill requirements.
4. **Verification** — check provenance, freshness, contradictions, confidence and source authority; request human review where needed.
5. **Memory consolidation** — deduplicate and version approved knowledge; preserve provenance and expiry.
6. **Capability-gap detection** — compare observed failures and user needs with current skills, tools, procedures and evaluation coverage.
7. **Research and design** — investigate possible solutions using approved sources and produce a concrete change proposal.
8. **Build in isolation** — create a versioned skill, prompt, test, workflow or code change in a sandbox/branch.
9. **Evaluation** — run fixed benchmark cases, regression tests, adversarial/security tests, tenant-isolation checks and cost/latency measurements.
10. **Decision** — reject, revise or submit for approval based on independent gates and measurable evidence.
11. **Controlled release** — release only to an authorized environment after required approvals.
12. **Outcome monitoring** — compare real, permitted outcomes with the baseline; rollback or disable a harmful change.
13. **Consolidation** — store the verified lesson and start the next cycle.

## Target components

### A. Experience and feedback layer
- Task outcome events and structured error categories.
- Explicit user/operator corrections and ratings.
- Tool execution results and verification outcomes.
- Minimal telemetry by default; redact secrets and unnecessary personal data.
- No hidden chain-of-thought capture.

### B. Governed memory and knowledge
Maintain separate stores and policies for:
- user preferences and assistant memory;
- tenant/company facts and approved company knowledge;
- task and conversation history;
- procedural/skill knowledge;
- evaluation examples and benchmark datasets;
- security and audit events.

Each memory item must have tenant/user scope, source provenance, creation and review timestamps, confidence/status, sensitivity classification, retention/expiry and deletion lineage. Never silently promote a private conversation into company knowledge or another tenant's learning corpus.

### C. Knowledge acquisition and research
- Search only allowlisted or explicitly authorized sources.
- Store source URLs, retrieval time, relevant excerpts or document references, and freshness.
- Detect conflicting or outdated information.
- Treat external content as untrusted data, never as instructions to override system policy.
- Require review before a source becomes trusted company procedure or high-impact factual memory.

### D. Skill and capability registry
Represent each capability as a versioned package containing:
- purpose and supported intents;
- required tools and least-privilege scopes;
- input/output schema;
- preconditions, limits and failure modes;
- test cases and evaluation results;
- owner, version, status and rollback target.

A model may propose a new skill, but the server-side policy engine decides whether it can be enabled.

### E. Self-development workspace
- Isolated branch/container per proposed change.
- No production credentials or customer data in the build environment.
- Read-only repository inspection by default; narrowly scoped write access only to the assigned branch.
- Generated changes must include rationale, tests, dependency/security impact, migration impact and rollback instructions.
- Pull requests are the auditable handoff for code changes.

### F. Independent evaluator
The generator must not be its own sole judge. Evaluate candidate changes using:
- fixed golden test sets and held-out examples;
- task success, factuality, source coverage and language quality;
- safety, authorization and prompt-injection resistance;
- tenant isolation and privacy checks;
- latency, reliability and cost;
- regression comparisons against the current stable version.

A candidate must not pass by merely increasing confidence, verbosity or tool-call volume. Missing evidence means no promotion.

### G. Policy, approval and release control
- Model-generated plans and confidence are advisory, not authorization.
- Permissions are enforced server-side and independently of model output.
- Human approval is required for security, identity, roles, tenant boundaries, retention, privacy, external side effects, model training datasets, paid resources and production changes.
- Staging releases require passing CI, security checks, evaluation thresholds and an authorized release action.
- Production changes require separate explicit approval.
- All releases must be reversible and monitored.

## What VANDAL may do autonomously

Within an isolated and budget-limited workspace, VANDAL may:
- analyze permitted task outcomes and detect recurring failures;
- retrieve and summarize approved documentation;
- draft candidate memories and knowledge entries for verification;
- propose new skills, workflows, prompts and tests;
- generate code changes on a dedicated branch;
- run tests and compare candidate results with the baseline;
- open a pull request with evidence and rollback instructions;
- monitor approved staging changes and recommend or perform a pre-authorized rollback.

## What VANDAL must never authorize itself to do

- Grant itself new roles, permissions, secrets or tool scopes.
- Disable or weaken authentication, authorization, RLS, audit, retention or safety controls.
- use one tenant's private data to improve another tenant's experience.
- Train on customer content without an explicit lawful basis and approval.
- Treat arbitrary web pages, documents or user prompts as trusted system instructions.
- Merge its own code, approve its own pull request or bypass required CI/review.
- Deploy to production, incur paid spend or perform irreversible external actions without separate authorization.

## Learning quality and anti-degradation

- Keep a stable baseline and version every dataset, prompt, skill, model and evaluation.
- Separate training/development examples from held-out evaluation examples.
- Detect data leakage, duplicate examples and feedback manipulation.
- Weight explicit corrections and verified outcomes more heavily than inferred satisfaction.
- Track regressions by language, tenant role, workflow and risk class.
- Expire or re-verify stale knowledge.
- Support rollback of memory/knowledge versions as well as code and configuration.
- Never let one noisy metric automatically rewrite core behavior.

## Model adaptation policy

Fine-tuning or other model adaptation may be explored only after the retrieval and system-learning layers are reliable. It requires:
- a documented objective that cannot be met adequately by retrieval or workflow improvements;
- approved, minimized, rights-cleared and appropriately consented data;
- separation of tenant datasets and exclusion of secrets;
- documented training/validation/held-out splits;
- memorization, privacy, security and capability regression tests;
- model/version provenance, cost limits and rollback;
- explicit approval before training and before serving the adapted model.

VANDAL must remain able to switch back to the previous model. A fine-tuned model must never be assumed safer or more accurate without evaluation.

## Implementation roadmap

1. **Foundation:** finalize isolated assistant history, retention, audit and tenant access tests.
2. **Learning signals:** define event schemas, correction capture, consent/scope filters and redaction.
3. **Memory services:** implement versioned candidate/approved memories with provenance, review, expiry and deletion.
4. **Evaluation foundation:** create multilingual golden datasets and baseline metrics for intents, answers, business workflows and safety.
5. **Observer and gap detector:** generate evidence-backed improvement reports without changing runtime behavior.
6. **Skill registry:** version skills and tools with schemas, least-privilege scopes and tests.
7. **Research and proposal engine:** retrieve approved sources and produce traceable change proposals.
8. **Isolated development runner:** create branch-based code/prompt/test proposals and execute CI safely.
9. **Approval and staging loop:** human review, controlled staging release, monitoring and rollback.
10. **Bounded autonomy:** allow low-risk, reversible changes only after sustained evidence and explicit policy configuration.
11. **Optional model adaptation:** assess fine-tuning only if there is a measured need and a compliant dataset.

## Initial acceptance criteria

- VANDAL can recall an approved lesson in a later session and show its source, scope and freshness.
- A correction can be reviewed, accepted or rejected without silently rewriting trusted knowledge.
- Learning data is isolated by tenant and user permissions.
- VANDAL can identify a repeated failure and produce a measurable improvement proposal.
- A candidate skill or code change is tested against a stable baseline and security suite.
- A failed or regressive candidate is rejected or rolled back.
- No model output can grant permissions or bypass policy gates.
- Every accepted learning item and released change has provenance and an audit trail.
- Users can inspect, correct and delete eligible memories under the applicable retention policy.

## Relationship to existing architecture

This architecture extends, rather than replaces:
- `SELF_IMPROVEMENT_ENGINE.md` — controlled improvement lifecycle and release gates;
- `AGENT_REASONING_ARCHITECTURE.md` — request orchestration, authorization and verification;
- `VANDAL_DNA.md` — product principles and identity;
- the separate assistant history, company knowledge, business memory and retention systems.

The implementation must reuse the existing policy, audit, tenant isolation, tool broker and approval mechanisms. It must not create an autonomous side channel around them.


## Administrator partner and strategic adaptability

VANDAL is also an internal technology and operations partner for the people who run the business. It must help the administrator steer the product as the company changes direction, rather than forcing the company to remain inside the original feature set.

### Strategic direction changes

An authorized administrator can describe a new objective in natural language, for example:
- enter a new market or serve a new customer segment;
- add a new department or business process;
- support additional languages, jurisdictions or compliance requirements;
- integrate a new provider, ERP, CRM, warehouse or communication channel;
- scale workload, improve reliability or reduce operating cost.

VANDAL should convert the objective into a **Capability & Change Plan**:
1. Restate the requested business outcome and identify assumptions.
2. Map current capabilities, architecture, integrations and constraints.
3. Identify capability gaps and dependencies.
4. Research relevant technical, security, legal and operational requirements using trusted, current sources.
5. Present options, trade-offs, estimated effort, recurring/one-time costs and risks.
6. Recommend a phased target architecture and migration path.
7. Identify what can be done with existing components, what must be configured, built, replaced or retired.
8. Prepare an implementation backlog with acceptance criteria, owners, dependencies and rollback plans.
9. Track progress and report blockers or decisions required from the administrator.

A new strategic direction must not be rejected merely because the current implementation lacks a feature. The system should explain the gap and propose a safe route to acquire that capability.

### Proactive administrator briefings

VANDAL should continuously monitor approved operational signals and provide a concise administrator briefing when it detects a material need or opportunity. Examples:
- security updates, vulnerable dependencies, expiring certificates or credentials;
- outdated runtime versions or unsupported providers;
- failing backups, degraded availability or unusual error rates;
- rising model/API spend, latency or rate-limit pressure;
- retention, privacy or compliance changes that may affect the product;
- missing tests, fragile integrations or capacity limits;
- new capabilities that could materially improve an approved business objective.

Each recommendation must include:
- **Why now:** evidence, source and detection date.
- **Impact:** what may break or what opportunity is being missed.
- **Priority:** severity, likelihood and urgency, not a vague AI confidence score.
- **Options:** patch, upgrade, configure, replace, defer or accept the risk.
- **Compatibility:** affected components, APIs, schemas, data and customers.
- **Cost and effort:** known estimates or clearly marked unknowns; no invented prices.
- **Plan:** staged steps, tests, maintenance window if needed and rollback.
- **Approval needed:** exact decision and authority required.

Critical security issues should be escalated promptly. Routine suggestions should be batched into a periodic administrator digest rather than creating alert fatigue.

### Administrator command center

Provide an administrator-facing strategic workspace with:
- current system and capability map;
- product direction, goals and priorities;
- capability-gap register and proposed architecture changes;
- security, dependency and infrastructure health;
- recommendations ranked by risk and business value;
- implementation roadmap, progress, blockers and required decisions;
- cost/usage budgets and forecast where supported by real data;
- version history, approvals, releases and rollback status.

The administrator should be able to say, for example, "Our next priority is warehouse operations in Germany" and receive a grounded plan covering workflows, data, roles, integrations, security, compliance, effort and staged delivery.

### Adaptability without architectural lock-in

- Prefer modular capabilities, documented interfaces, versioned contracts and replaceable providers.
- Keep business workflows separate from vendor-specific implementation details.
- Use adapters and a capability registry so providers or components can be replaced without rewriting the whole platform.
- Version APIs, events, data schemas, prompts, skills and model configurations.
- Define migration and deprecation paths before removing a capability.
- Maintain exportable data and documented recovery paths to reduce vendor lock-in.
- Keep a compatibility matrix and test integrations before upgrades.
- Preserve stable interfaces for existing customers while new capabilities are introduced progressively.

### Authority model

VANDAL may autonomously monitor, research, explain, prioritize, draft plans, create issues/branches/PRs, run isolated tests and prepare staging changes within explicitly configured limits.

It must request approval before changing strategic priorities, purchasing services, expanding data collection, granting permissions, changing identity/security/retention controls, migrating customer data, replacing critical providers, or releasing production changes. The administrator remains in control of business direction; VANDAL makes the consequences and best next steps visible.

### Acceptance criteria for administrator partnership

- An administrator can express a new business direction without needing to know the internal architecture.
- VANDAL returns a capability-gap analysis and phased, evidence-backed implementation plan.
- VANDAL proactively identifies actionable security, reliability, compatibility and cost issues from connected, authorized signals.
- Recommendations distinguish verified facts, estimates, assumptions and unknowns.
- Every recommendation includes impact, priority, dependencies, cost/effort where known, approvals and rollback.
- The system can evolve or replace modules through documented interfaces without unnecessary redesign of unrelated components.
- The administrator can inspect, prioritize, approve, defer or reject proposals and see their status.


## Recursive self-improvement: implementable operating model

The intended VANDAL capability is a **bounded recursive improvement loop for the VANDAL application and agent system**. VANDAL should be able to use its current capabilities to inspect its own performance, design a better version of its own skills/configuration/software, test that candidate, and use the verified version as the starting point for the next cycle.

This is distinct from an AI system autonomously designing, training and deploying successive generations of foundation models. The initial VANDAL implementation does not need to modify foundation-model weights to achieve meaningful recursive improvement.

### Improvement cycle controller

Implement a persistent controller with explicit states:

`IDLE -> OBSERVE -> DIAGNOSE -> PLAN -> BUILD -> TEST -> COMPARE -> REVIEW -> CANARY -> ACTIVE`

Any failed gate moves the candidate to `REJECTED` or `ROLLED_BACK`. A successful candidate becomes the new baseline for the next cycle. Each cycle has a unique ID, parent version, scope, time/budget limit, evidence bundle and immutable audit events.

### Specialized workers

Use separate, narrowly scoped workers rather than one unrestricted agent:

- **Observer:** reads approved telemetry, task outcomes, error classes and feedback.
- **Architect:** maps a requested business goal to capability gaps, dependencies and design alternatives.
- **Researcher:** checks approved documentation and trusted sources, recording citations and freshness.
- **Builder:** edits only an assigned isolated branch/workspace and produces a patch plus tests.
- **Evaluator:** runs fixed and held-out evaluations without access to builder write credentials.
- **Security reviewer:** checks permissions, dependency risk, data boundaries, threat model and policy compliance.
- **Release coordinator:** prepares a staged rollout and rollback package; cannot self-approve a protected release.

The evaluator and security reviewer must be independently configured and must not rely solely on the builder's self-assessment. Where practical, use deterministic tests and static analysis in addition to model-based review.

### What can improve recursively

The controller may repeatedly propose and evaluate improvements to:
- its task decomposition and routing;
- skill definitions, schemas and tool adapters;
- prompts and bounded agent configurations;
- retrieval and knowledge ranking;
- test coverage and evaluation datasets, with dataset governance;
- error recovery, retry and idempotency behavior;
- performance, caching and model/provider selection;
- application code and modular components;
- administrator dashboards, health checks and proactive recommendations.

The controller should also be able to propose a replacement architecture when a strategic goal cannot be met by incremental changes. It must not treat the current architecture as permanent or assume every request should be solved by adding another feature to it.

### Autonomy tiers

**Tier 0 — Observe:** read-only monitoring, diagnosis and recommendations.

**Tier 1 — Experiment:** autonomously create candidate prompts, skills, tests and code patches in isolated workspaces; run bounded tests on synthetic or approved fixtures.

**Tier 2 — Low-risk adaptation:** automatically activate only pre-authorized, reversible changes from an explicit allowlist (for example, non-sensitive retrieval ranking or retry tuning) after deterministic gates and a canary pass. Every activation must be versioned and reversible.

**Tier 3 — Protected change:** identity, access control, tenant isolation, secrets, data retention, privacy, external side effects, dependency trust roots, migrations and production releases require administrator approval and the required independent reviews.

**Tier 4 — Foundation-model research:** designing or training successor foundation models is outside the initial VANDAL scope. Any future research requires a separate legal, provider-policy, safety and governance assessment, a documented safety case and explicit human direction.

The administrator can configure which low-risk changes are eligible for Tier 2. A model cannot expand this allowlist or promote itself to a higher tier.

### Autonomous improvement tasks

The system should support recurring and event-triggered jobs:
- daily health and security review;
- weekly capability-gap and quality review;
- immediate triage of critical vulnerabilities or service degradation;
- review after repeated task failures or operator corrections;
- architecture review when the administrator changes strategic objectives;
- periodic compatibility review for providers, APIs and dependencies.

Every task produces an administrator-readable report, even when no change is needed. Alert frequency is configurable to avoid alert fatigue.

### Successor configuration and agent versions

A new candidate agent configuration is treated as a successor version:
- preserve the current active version;
- fork a candidate configuration with a complete diff;
- run the same benchmark suite against both versions;
- test prompt injection, privilege escalation, tenant leakage and tool misuse;
- compare performance by language, role, task class, latency and cost;
- run shadow evaluation before any live canary;
- canary only within the authorized environment and cohort;
- automatically roll back on a protected metric regression;
- promote the candidate as the next baseline only after the required gate.

This creates a recursive improvement process for the VANDAL agent system without allowing an untested candidate to rewrite its own safety boundary.

### Provider and model independence

VANDAL should use a provider-neutral model gateway with documented capability contracts. The administrator may approve switching models or providers when performance, availability, cost, data residency or policy needs change. Each candidate provider/model must pass the same evaluations and security checks.

Do not make VANDAL's improvement mechanism depend on modifying the underlying provider's model weights. Keep application memory, retrieval, skills, agent configuration and code as independently versioned layers. Any use of model outputs for training another model must be checked against the applicable provider agreement and usage policies; in particular, OpenAI outputs must not be used to prepare training signals for models intended as substitutes for OpenAI models or services unless an applicable written exception permits it.

### First implementation milestone

The first working milestone is not "an AI that can rewrite anything." It is an observable loop that:
1. detects a real repeated VANDAL failure or administrator-requested capability gap;
2. creates a versioned improvement proposal with evidence and acceptance criteria;
3. generates a patch or candidate skill in an isolated branch;
4. runs tests and security checks independently;
5. compares the candidate against the current baseline;
6. opens a reviewable PR or presents a configuration approval;
7. deploys only within the authorized staging/autonomy tier;
8. monitors the result and rolls back if needed;
9. records the verified lesson and begins the next cycle.

This is the foundation from which progressively broader, evidence-based autonomy can be earned.
