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
