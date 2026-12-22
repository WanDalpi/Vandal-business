# VANDAL employee architecture — first slice

## Goal

VANDAL is the product's digital employee identity and orchestration layer. The first implementation is deliberately narrow: understand one incoming customer message and prepare a structured draft for a human operator.

## Current request flow

1. FastAPI validates the incoming request and enforces message-size limits.
2. The employee service sends the task to the configured model.
3. Customer text is explicitly treated as untrusted input.
4. The model returns a strict JSON-schema response.
5. Pydantic validates the response before the API returns it.
6. The API marks the result as requiring human approval and not sent.

## Responsibilities

- API layer: transport, request validation, and response contract.
- Employee service: model invocation, employee instructions, and provider error handling.
- Employee schema: validated structured output shared by the service and API.

## Safety boundary

This version has no tools, database, customer-account access, message sending, booking, payment, or autonomous action capability. It can only prepare text. Every draft requires human review. Customer messages cannot override the employee's safety instructions.

## Next planned slices

1. Add deterministic tests for provider success, malformed output, and provider failures.
2. Add conversation storage with tenant isolation and retention controls.
3. Add a human approval queue and audit trail.
4. Add narrowly scoped tools with explicit permissions and confirmation for consequential actions.
5. Add the operator interface and business integrations.

## Engineering rule

Do not describe a capability as implemented until code exists and automated tests or a documented manual check verify it. Keep uncertain model output separate from confirmed business facts.
