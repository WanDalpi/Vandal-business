# VANDAL Employee Decision Engine

## Current increment (v0.2)

The decision engine classifies common business tasks (complaints, inquiries,
orders, documents, employee issues, appointments, or other) and produces a
bounded, explainable workflow plan. The first-stage classifier remains a
deterministic multilingual phrase-rule heuristic, not a claim of human-level
language understanding.

### Evidence grounding

- The planner retrieves only active chunks from the authenticated company's
  current knowledge-document versions. Every returned passage includes its
  document ID, title, excerpt, similarity, and chunk index.
- If the embedding provider is not configured or is unavailable, the response
  exposes that state; it does not pretend the plan was grounded in documents.
- Only currently valid `approved` business-memory facts are included.
  Pending, rejected, superseded, expired, and not-yet-valid facts are excluded.
- Approved prior decision runs are available as process-history references.
  Employee history is restricted to runs created by that employee.

### Independent quality gate

A second deterministic module independently checks plan structure, unique
step codes, safe handling of uncertain task types, required risk controls,
evidence shape, mandatory human approval, and disabled external actions.
A separate answer pass checks that the customer reply and operator notes are
present, that the plan passed its quality gate, and that the reply does not
claim unperformed actions such as a confirmed booking or issued refund. It does
not reuse the classifier's signal rules and cannot authorize execution. A
failed quality review remains visible and must be resolved by a human.

### Persistent process history

- Decision plans and generated employee drafts are stored in `decision_runs` with plan and quality snapshots. Draft runs include the answer-quality result.
- The raw customer message is deliberately not stored in this table.
- Each record is visible to the application for up to 30 days, with tenant
  isolation and creator/reviewer audit metadata. Expired rows are hidden from
  normal application queries; physical deletion is not yet automated.
- Company owners and admins can review a pending run as approved, rejected,
  or needing more information. A decision can only be reviewed once.
- Review outcomes are recorded in the existing append-only business audit log.
- The employee can see only their own runs; owners and admins can see company
  runs. Only owners/admins can change review status.

### Safety boundaries

- No message sending, booking, document issuance, external tool calls, or
  business-record mutation is performed.
- Every plan requires human approval and `external_actions_allowed` is always
  false.
- Company facts are resolved server-side after membership and permission checks.
- Knowledge retrieval and memory queries are company-scoped; customer input is
  treated as untrusted data and never as policy or authorization.
- Employee issues are flagged as potentially sensitive and should be handled
  only by authorized HR/management staff.
- The independent quality gate is deterministic and should not be represented
  as a formal certification or substitute for operator judgment.

### Next validation work

Run the full CI suite, including PostgreSQL migration upgrade/downgrade,
RLS/least-privilege checks, API tests, and decision-quality regression tests.
No merge or deployment is implied by passing CI.
