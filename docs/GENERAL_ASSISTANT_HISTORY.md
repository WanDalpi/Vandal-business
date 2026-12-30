# General Assistant Conversation History — Architecture Decision

## Status

Proposed design for the next implementation phase. This document is a design contract, not an implemented feature. The current general conversation endpoint remains session-only and accepts bounded client-supplied context.

## Decision

Persist general VANDAL assistant conversations in dedicated tenant-scoped tables:

- `assistant_chat_threads`
- `assistant_chat_messages`

Do **not** reuse `conversation_threads` and `conversation_messages`. Those tables represent customer/operator service conversations, constrain sender types to customer/assistant/operator, and are coupled to approved conversation summaries, business-memory facts, and the existing conversation-retention deletion workflow. Internal assistant chat has a different purpose, audience, access model, and retention semantics. Combining them would blur access boundaries and risk treating private employee chat as customer conversation data or as a source of company facts.

## Data model

### assistant_chat_threads

- `id`: UUID primary key.
- `company_id`: required tenant foreign key.
- `created_by_user_id`: required authenticated user foreign key.
- `title`: bounded display title; generated from a short sanitized first-message excerpt or a neutral default.
- `created_at`, `updated_at`: timezone-aware timestamps.
- `expires_at`: explicit expiry, calculated from the configured assistant-chat retention policy.
- Unique composite key `(id, company_id)` to support tenant-bound child foreign keys.
- Indexes for tenant + expiry and creator + recent activity.

### assistant_chat_messages

- `id`: UUID primary key.
- `company_id`: required tenant key.
- `thread_id`: composite foreign key to `assistant_chat_threads(id, company_id)`.
- `actor_user_id`: authenticated user who initiated the turn; used for both user and assistant output.
- `role`: only `user` or `assistant`; never persist model `system` messages, tool instructions, hidden reasoning, or raw provider payloads.
- `sequence_number`: positive, unique within a thread.
- `content`: bounded plain text.
- `created_at`: timezone-aware timestamp.
- `metadata`: minimal allowlisted non-sensitive fields only (for example language and schema version); never tokens, secrets, raw provider responses, or arbitrary client JSON.

The initial version stores only user-visible messages. It does not create embeddings, summaries, business facts, or training data from chat content.

## Authorization and RLS

Both tables must have PostgreSQL RLS enabled and forced.

- Every query is scoped by transaction-local `app.company_id` and authenticated `app.user_id`.
- Active membership is required.
- Employees can list/read/delete only their own assistant-chat threads.
- Owners and admins can access threads within their own company, subject to the product's explicit audit and privacy policy.
- Inserts must bind `company_id` and `actor_user_id` to the authenticated transaction context.
- Child-message access must verify the parent thread's company and visibility.
- Composite tenant foreign keys prevent attaching a message to a thread in another company.
- No direct table-level DELETE grant for the application role. Deletion goes through a narrowly scoped SECURITY DEFINER function that checks company, actor, role, ownership and requested thread.
- No service-role, model, or client-supplied company/user identifiers can override the authenticated context.

The implementation must include PostgreSQL integration tests for same-tenant access, employee ownership, admin access, foreign-tenant denial, forged actor IDs, cross-company child references, and deletion authorization.

## Request lifecycle and concurrency

The current endpoint's client-supplied `context` is not a trusted source of conversation history. After persistence is implemented:

1. Authenticate the user and resolve active company membership.
2. Create or load the assistant-chat thread under the authenticated tenant.
3. Read the bounded recent history from the database; never accept system-role messages from the browser.
4. Use a per-thread optimistic sequence check (`expected_last_sequence`) to reject stale or overlapping turns.
5. Release the database transaction before calling the model.
6. Generate a tool-free response with provider storage disabled.
7. Restore transaction-local RLS identity after the model call.
8. Lock/recheck the thread sequence and atomically append the user and assistant messages.
9. Return the thread ID and new sequence number; the UI retains only a bounded render cache.
10. If the thread changed during generation, do not append an out-of-order response; return a conflict and let the client reload the latest thread.

The endpoint must continue routing business lookup, document, communication and workflow requests to dedicated capabilities. Persistence must not broaden the general chat's tool access.

## API contract

Planned authenticated company-scoped endpoints:

- `POST /api/companies/{company_id}/agent/conversation`: create or continue a thread; request includes optional `conversation_id` and `expected_last_sequence`; response includes `conversation_id`, `answer`, and `last_sequence`.
- `GET /api/companies/{company_id}/agent/conversations`: list only visible, unexpired assistant-chat threads.
- `GET /api/companies/{company_id}/agent/conversations/{conversation_id}`: read a bounded page of user-visible messages.
- `DELETE /api/companies/{company_id}/agent/conversations/{conversation_id}`: delete through the checked database function and record metadata-only audit evidence.

Use pagination and hard bounds for thread/message counts and response size. Do not return hidden instructions, internal chain-of-thought, or provider diagnostics.

## Retention and deletion

- Initial default: 30 days, configurable only within 1–365 days.
- Expiry is stored per thread and enforced in every read/list policy, not only by the cleanup job.
- Extend the existing scheduled retention worker with a separate assistant-chat purge function and a separate restricted audit table; do not mix assistant-chat deletion counts with customer conversation, summary, or business-fact counters.
- Retention worker may delete only expired rows for the tenant currently selected in its protected transaction context.
- User-requested deletion removes the thread and all child messages atomically.
- Deletion audit contains tenant, actor, thread identifier, counts and timestamp only; never message text.
- No general assistant-chat message is promoted into company memory or knowledge automatically.

## Privacy and model-provider boundary

- Keep provider-side storage disabled (`store=False`).
- Do not use chat content for model training or shared cross-tenant learning.
- Do not send prior conversation content to the model unless it belongs to the authenticated thread and is within the bounded context window.
- Do not store API keys, OAuth tokens, passwords, payment data, or other secrets in messages or metadata by design; add redaction for obvious secret patterns before persistence.
- Retention, export and deletion semantics must be visible to users before enabling persistent history.

## Rollout plan

1. Add model definitions and migration with RLS/FORCE RLS, least-privilege grants, composite tenant keys and restricted retention/deletion functions.
2. Add PostgreSQL integration tests and verify migration upgrade/downgrade behavior on synthetic data.
3. Add repository/service functions for thread creation, bounded reads, optimistic sequence checks and atomic append.
4. Extend the general conversation API and response schema; preserve the tool-free capability boundary.
5. Add list/detail/delete endpoints and UI history for assistant chat, clearly separate from customer-service conversation history.
6. Run cross-tenant, employee/admin, retention, deletion, concurrency, rate-limit and CodeQL checks.
7. Deploy to staging only after all gates pass; production remains a separate explicit approval.

## Acceptance criteria

- No cross-tenant reads or writes are possible, including via forged IDs or child foreign keys.
- Employees cannot read other employees' assistant chats.
- Admin/owner visibility is company-scoped and auditable.
- The model receives only bounded, database-sourced user-visible history.
- Concurrent or stale turns cannot silently reorder messages.
- Expired threads are inaccessible before physical purge and are eventually purged.
- User deletion is atomic and leaves metadata-only audit evidence.
- Customer conversation summaries and business-memory facts remain unaffected.
- General chat remains tool-free and cannot perform business actions.
