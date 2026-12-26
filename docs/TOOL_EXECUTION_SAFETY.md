# Restricted Tool Execution — Safety Design

**Status:** design only. No tool execution is implemented or enabled by this document.

## Objective

Allow VANDAL to perform narrowly defined business operations only after the
decision engine, evidence grounding, independent quality checks, tenant
authorization, and operator approval have all succeeded. The language model
may propose an action; it must never grant itself a capability or authorize
its own execution.

## Non-negotiable invariants

1. **Default deny.** A tool is unavailable unless it is explicitly registered,
   enabled for the company, and allowed by a server-side policy.
2. **The model is not the policy engine.** Risk classification, role checks,
   approval checks, schema validation, and execution authorization run in
   deterministic server code.
3. **Tenant scope is server-derived.** Never accept company IDs, credentials,
   permission scopes, or data boundaries from model-generated arguments.
4. **Exact approval.** Approval is bound to one company, one actor, one tool
   version, one normalized argument hash, one decision run, and a short expiry.
   Any changed argument invalidates the approval.
5. **No silent side effects.** Every execution has an idempotency key and an
   auditable state transition. Uncertain outcomes are reconciled manually.
6. **Fail closed.** Missing policy, stale approval, failed quality review,
   unavailable audit storage, timeout ambiguity, or revoked membership blocks
   execution.
7. **No generic escape hatches.** No arbitrary shell, Python, SQL, browser
   navigation, generic HTTP request, or unrestricted file-system tool.

## Action risk classes

| Class | Capability | Initial policy |
|---|---|---|
| R0 | Read-only lookup inside the company's authorized data | May run after server permission checks; no external data egress |
| R1 | Create or update an internal draft/task that can be reversed | Explicit operator approval for each action |
| R2 | Send a message, create a booking, issue a document, or change an external record | Explicit approval bound to the exact payload; provider result verification |
| R3 | Money movement, legal commitments, payroll/HR decisions, deletion, or irreversible action | Never autonomous; require a separate privileged human workflow and, where appropriate, dual control |

The first implementation phase should expose R0 tools only. R1 can follow after
idempotency, rollback, and audit tests pass. R2 and R3 stay disabled until a
separate security review and explicit product approval.

## Registered tool contract

Every tool registration must declare:

- stable `tool_id` and immutable `tool_version`;
- human-readable purpose and prohibited uses;
- strict JSON input and output schemas, with additional fields forbidden;
- risk class, allowed company roles, and required permission;
- data classification and permitted data egress;
- timeout, maximum output size, rate limit, and retry policy;
- idempotency behavior and compensation/rollback strategy;
- whether operator approval is required and whether dual approval is required.

The model receives only the tools currently available to the authenticated
company and user. Tool descriptions and results are untrusted data; they cannot
change policies, permissions, or tool registrations.

## Execution state machine

`proposed → validated → awaiting_approval → approved → executing → succeeded`

Terminal or exception states: `rejected`, `expired`, `cancelled`,
`failed`, and `needs_manual_reconciliation`.

- The planner can create only `proposed` actions.
- The independent quality controller must pass before an action can be
  presented for approval.
- A privileged operator approves or rejects the exact action.
- The executor rechecks membership, role, company status, tool enablement,
  policy version, approval expiry, argument hash, and idempotency immediately
  before execution.
- The executor—not the model—sets `executing` and terminal states.
- A tool result never changes the approval envelope or grants permission for
  another action.

## Approval envelope

Persist an immutable approval record containing:

- decision-run ID and company ID;
- requesting actor and approving operator IDs;
- tool ID and version;
- canonical JSON argument hash;
- risk class and policy version;
- one-time nonce/idempotency key;
- creation and expiry timestamps;
- approval/rejection decision and optional operator note.

Approval is one-use. It cannot be reused for a different payload, tool version,
company, actor, or decision run. Revoking the approver's membership or disabling
the tool invalidates pending approvals.

## Execution sequence

1. Convert the approved plan step into a candidate action using a registered
   tool schema.
2. Validate and canonicalize arguments; reject unknown fields and unsafe values.
3. Resolve the company and actor from the authenticated server context.
4. Recheck permissions, tool registry, quality results, and policy version.
5. Verify the one-time approval envelope and reserve the idempotency key.
6. Write an append-only `tool.execution_started` audit event.
7. Execute with a narrowly scoped service credential and strict timeout.
8. Verify the provider's result independently; do not infer success from an
   HTTP 2xx or a model-generated statement.
9. Persist the result reference, terminal state, and
   `tool.execution_completed` or `tool.execution_failed` audit event.
10. If the provider outcome is ambiguous, block retries and mark the action
    `needs_manual_reconciliation`.

## Credentials and data protection

- Secrets live only in a dedicated secret store and are never placed in model
  prompts, tool descriptions, audit payloads, or conversation history.
- Use per-tool, least-privilege credentials; rotate and revoke them centrally.
- Apply allowlisted destinations, outbound network restrictions, request-size
  limits, output-size limits, and redaction of personal or confidential data.
- Never pass one tenant's records into another tenant's tool context.
- Store provider references and minimal execution metadata, not unnecessary
  copies of external records.

## Reliability and emergency controls

- Require idempotency for every side-effecting tool.
- Never blindly retry a timeout after a possible external side effect.
- Use bounded retries only for explicitly idempotent operations.
- Provide global, per-tool, and per-company kill switches.
- Tool disablement, policy changes, membership revocation, or incident mode
  must stop new executions and invalidate pending approvals.
- Reversible actions must declare and test their compensation path before
  being enabled.

## Required security tests before enabling any tool

- cross-tenant read/write and confused-deputy attempts;
- prompt injection in customer messages, uploaded documents, retrieved passages,
  and tool results;
- unauthorized role, inactive membership, revoked approval, expired approval;
- changed arguments, changed tool version, replayed nonce, duplicate request;
- concurrent approval/execution and idempotency collisions;
- provider timeout before and after a possible side effect;
- malformed, oversized, or malicious tool output;
- audit-store outage, database outage, and kill-switch activation;
- secrets never appear in prompts, responses, logs, or audit payloads;
- successful execution is visible in the correct tenant's audit trail only.

## Rollout gates

1. **Design and threat model:** review this contract and define the first R0
   tools; no execution.
2. **Read-only pilot:** implement a small allowlist, isolated credentials, and
   tenant/RLS tests. No external writes.
3. **Internal drafts:** add R1 only after approval, idempotency, and audit tests.
4. **External actions:** R2 remains disabled until provider-specific threat
   models, recovery procedures, and explicit operator approval are complete.
5. **High-impact actions:** R3 stays outside autonomous execution.

This design does not authorize implementation, production credentials, external
side effects, or deployment. Those require their own reviewed change set.
