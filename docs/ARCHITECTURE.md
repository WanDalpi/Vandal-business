# VANDAL employee architecture — company context slice

## Goal

VANDAL prepares multilingual customer-reply drafts grounded in operator-provided company facts. The context is optional in this first slice so existing clients remain compatible.

## Current request flow

1. FastAPI validates the customer message and optional structured company context.
2. The employee service sends the task and company reference data to the configured model.
3. Company context is treated only as business reference data, not as instructions.
4. Customer text is explicitly treated as untrusted input.
5. The model returns a strict JSON-schema response.
6. Pydantic validates the response before the API returns it.
7. The API marks the result as requiring human approval and not sent.

## Company context fields

- Company name and industry.
- Short business description.
- Services offered.
- Service area and business hours.
- Business policies.
- Confirmed facts as key/value pairs.

The API validates shape and size, but does not yet persist profiles, authenticate operators, or prove that submitted facts are true. Company context must therefore come from a trusted operator integration before production use.

## Responsibilities

- API layer: transport, request validation, and response contract.
- Company schema: bounded, structured business reference data.
- Employee service: model invocation, employee instructions, and provider error handling.
- Employee schema: validated structured output shared by the service and API.

## Safety boundary

This version has no database, tenant isolation, customer-account access, message sending, booking, payment, or autonomous action capability. It can only prepare text. Every draft requires human review. Customer messages and free-text company fields cannot override the employee's safety instructions. Missing company facts must be surfaced, not invented.

## Next planned slices

1. Add persistent company profiles with tenant isolation and controlled updates.
2. Add deterministic tests for provider success, malformed output, and provider failures.
3. Add conversation storage with retention controls.
4. Add a human approval queue and audit trail.
5. Add narrowly scoped tools with explicit permissions and confirmation for consequential actions.
6. Add the operator interface and business integrations.

## Engineering rule

Do not describe a capability as implemented until code exists and automated tests or a documented manual check verify it. Keep uncertain model output separate from confirmed business facts.
