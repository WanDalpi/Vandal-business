# VANDAL Employee Decision Engine

## First increment (v0.1)

The decision engine adds a deterministic, explainable triage layer before any
AI-generated response. It classifies common business tasks (complaints,
inquiries, orders, documents, employee issues, appointments, or other), lists
the company-profile fields available to the planner, identifies information
that must be collected, and returns a bounded procedure with explicit steps
and risk flags.

### Design boundaries

- Classification is a multilingual phrase-rule heuristic, not a claim of
  human-level understanding. Confidence is conservative and ambiguous ties
  fall back to manual triage.
- The planner does not select permissions, call tools, send messages, create
  bookings, issue documents, or mutate business records.
- Every plan requires human approval. External actions are always disabled.
- Company context is supplied only after server-side company membership and
  permission checks; callers cannot submit their own company facts.
- Customer content remains untrusted input. The plan is advisory and must not
  be treated as policy or authorization.
- Workflow steps are codes plus operator-readable descriptions. Later work
  can localize descriptions and ground each step in approved procedures and
  cited knowledge sources.
- The next increment should add multilingual evaluation fixtures, calibrated
  classification, retrieval citations, and persistent approved process runs.
