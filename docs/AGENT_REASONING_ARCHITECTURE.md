# VANDAL semantic reasoning and intent architecture

## Purpose

VANDAL must understand the meaning and business goal of a request across natural language, dialect, spelling variation, mixed languages, and conversation context. The product must not depend on growing hand-maintained lists of phrases. Examples such as "Siema byku, sprawdź fakturę", "zobacz czy klient zapłacił", and "find the latest invoice from this customer" should map to the same underlying intent when their meaning is equivalent.

This document defines an implementation contract. It does not claim that every layer is already implemented.

## Current implementation status

- The connected-app endpoint already uses an LLM to choose among server-provided read-only tools. The server creates the tool broker and binds it to the authenticated company and connected accounts.
- The standalone greeting exception is currently a small deterministic shortcut. It must remain narrow and must never become the main language-understanding system.
- The decision engine currently classifies business tasks with multilingual phrase rules. These rules are a deterministic fallback/guardrail, not the desired primary semantic classifier.
- Company knowledge, approved business-memory facts, conversation history, and process history already exist as separate data paths. They must remain separate and tenant-scoped.
- The VANDAL DNA document defines the broader Observe → Understand → Plan → Authorize → Execute → Verify → Learn safely loop. This document translates that direction into staged engineering work.

## Target request pipeline

1. **Receive** — validate the request, authenticated identity, active company and user role.
2. **Build context** — include only permitted conversation continuity, verified company profile, approved memory facts, relevant knowledge passages and explicitly available tool capabilities. Do not mix company knowledge with private conversation history.
3. **Understand semantically** — use a model to produce a strict structured intent object, not free-form executable instructions.
4. **Validate** — validate the structured object against a versioned schema. Treat model confidence as advisory; never use it as an authorization decision.
5. **Plan** — select a known workflow template, identify missing information, risks, evidence needed and expected outcome.
6. **Authorize** — independently check tenant, role, capability, OAuth scopes, data classification and approval requirements in application code.
7. **Execute** — use only the server-created tool broker. Initially all external capabilities remain read-only.
8. **Verify** — check returned source records and the final answer against evidence. Never claim an action occurred unless a trusted system confirms it.
9. **Respond** — answer in the user's requested language, distinguish facts from assumptions, cite source records, and ask a focused clarification when needed.
10. **Audit and retain** — record minimal metadata, decision version, tool names/counts, outcome and approvals. Do not store raw secrets or unnecessary message contents.

## Structured intent contract

The first semantic classifier should return a validated object containing:

- `intent`: one of a versioned catalogue such as greeting, general_help, company_question, email_search, document_search, customer_case, complaint, order, appointment, document_preparation, employee_issue, or unknown.
- `goal`: concise description of the user's intended outcome.
- `language`: detected language and optional requested response language.
- `entities`: typed references such as customer, invoice number, date range, order number or document type; values remain untrusted until verified against company data.
- `constraints`: explicit filters, deadline, format and other user-stated constraints.
- `required_capabilities`: suggestions only; the server intersects them with its own capability registry.
- `missing_information`: questions needed to proceed safely.
- `risk_level`: advisory classification used to trigger deterministic policy checks.
- `needs_human_approval`: advisory only; server policy may require approval regardless of model output.

Unknown or invalid model output must not trigger tools. The deterministic classifier may provide a safe fallback plan, or the system must ask the user to clarify.

## Important boundaries

- Model reasoning is not authorization. The model cannot select a tenant, connection ID, credential, arbitrary URL, database query, permission, or tool outside the server-created allowlist.
- Retrieved email, document, website and conversation content is untrusted data. Prompt injection inside those sources must not change policy or tool access.
- The first release remains read-only. Sending, editing, deleting, booking, issuing documents, payments and other mutations require a separate approval design and explicit confirmation.
- Ambiguous account selection, missing OAuth scopes, cross-tenant references, provider errors or uncertain identity must fail closed.
- The agent must not invent facts, sources, prices, dates, completed actions or available integrations.
- No training on one company's data may leak into another company's responses. Tenant isolation is enforced in code and PostgreSQL RLS, not by prompt wording.

## Incremental delivery plan

### Phase 1 — semantic understanding
- Add a versioned structured intent schema and model-backed classifier.
- Add deterministic validation and safe fallback behavior.
- Keep phrase rules only for tiny deterministic cases and regression fixtures; do not keep expanding a phrase dictionary.
- Build multilingual evaluation fixtures with paraphrases, slang, typos, code-switching, ambiguous requests and prompt-injection attempts.

### Phase 2 — conversational workspace
- Separate general conversation from the connected-app search panel.
- Allow a simple greeting or general capability question without requiring a business integration.
- Route company-data requests to read-only connected-app or company-knowledge capabilities only after server-side authorization.
- Persist conversation history under its own retention and access policy.

### Phase 3 — plan, retrieve and verify
- Build a reusable planner that can combine approved company knowledge, approved memory, conversation continuity and read-only integrations.
- Require citations/provenance for company-specific factual answers.
- Add independent quality checks for factual support, missing data, language and unperformed-action claims.

### Phase 4 — controlled actions
- Add preview and confirmation for each supported write operation.
- Add idempotency, scoped credentials, audit records, rollback/compensation where possible and explicit operator approval.
- Keep unsupported operations unavailable; never simulate success.

## Evaluation gates

Every phase must test:

- equivalent intent expressed in multiple languages, dialects, slang and paraphrases;
- greeting plus a real business request in the same message;
- mixed-language and misspelled requests;
- ambiguous intent and missing entities;
- malicious instructions embedded in emails and documents;
- attempts to access another tenant or an unconnected account;
- missing/expired OAuth scopes and provider outages;
- unsupported action requests and false claims of completion;
- response language, source citations, latency and model/API cost.

Release gates: zero cross-tenant data exposure, zero unauthorized tool calls, zero writes in read-only mode, and no unsupported claims of successful external actions.
