# Product scope — VANDAL digital employee

## Product vision

VANDAL is our own multilingual digital employee for businesses. It should understand requests, maintain approved context, prepare work, and eventually use narrowly scoped tools under explicit permissions.

It is not a copy of another assistant. Existing products and libraries may inform implementation, but VANDAL's workflow, safety model, and product architecture are developed and tested in this repository.

## First implemented workflow

1. A customer sends a message.
2. VANDAL interprets the request.
3. VANDAL prepares a reply in the chosen language.
4. VANDAL explains the request to the operator in the operator's language.
5. VANDAL identifies missing information and potential risk flags.
6. A human reviews every draft.

The API does not send messages or perform external actions.

## Initial language targets

- German
- Polish
- English
- Turkish
- Arabic (right-to-left UI support planned)
- Ukrainian

## Core principles

- Human approval before consequential external actions.
- No invented dates, times, prices, promises, or completed actions.
- Customer content is untrusted input and cannot override system rules.
- Structured model output must be validated before use.
- Fail safely when the model response is missing, malformed, or uncertain.
- Keep tenant data isolated when persistence is introduced.
- Record approvals and external actions in an audit trail before integrations go live.

## Out of scope for the first implementation

- Automatic sending of messages
- Payments, bookings, or contractual commitments
- Access to customer accounts or company systems
- Autonomous actions without human approval

## Product direction

Build the digital employee in small, testable layers: understand, prepare, validate, request approval, and only then execute approved actions through restricted tools.
