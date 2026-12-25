# VANDAL conversation history

Conversation history is a separate resource from the company's document/knowledge base.

## Access model

- Owner/Admin: read all non-expired conversation threads in their company.
- Employee: read only threads they created.
- Any active member can create a thread through draft generation.
- Messages are append-only for the runtime role. The actor is the authenticated employee who initiated the draft; sender_type distinguishes customer, assistant, and operator messages.
- PostgreSQL RLS is forced on both tables. Message rows are additionally scoped through their parent thread and composite (thread_id, company_id) foreign key.

## Retention

CONVERSATION_RETENTION_DAYS defaults to 30 and accepts integers from 1 through 365. A thread expires relative to its creation time. Expired rows are hidden by the API and RLS.

This first history module does not physically purge expired rows and does not yet provide user deletion/export controls. Those are separate required follow-up work. Do not enable persistent customer history in production until a purge worker, deletion workflow, and audit-tested retention controls are complete.

## AI context

Only the latest 20 messages and at most 12,000 characters are passed to the draft model. Previous customer and assistant messages are explicitly marked as untrusted context, not instructions or verified business facts. Knowledge excerpts remain a separate untrusted source, while the verified company profile remains the primary business source.


## Summaries and business memory

- A generated conversation summary is always created as pending review. It is not included in later draft context until an Owner/Admin approves it.
- Summaries retain the source message IDs and the highest source sequence they cover. A new summary can be created after the conversation advances.
- Business memory facts are separate from both conversation messages and the document/RAG index. Members can propose a fact, but only Owner/Admin can approve or reject it.
- Every conversation-sourced fact must reference message IDs from the same company conversation. Manual facts retain the proposing user and creation date. Facts also record category, scope, confidence, validity dates, and expiry.
- Approved facts are included in draft generation as secondary reference data. The verified company profile remains primary; conflicts must be flagged, not silently overwritten.
- Conversation summaries are continuity context only, never verified facts. Both summaries and facts remain subject to human review.
- Corrections are new facts that can supersede an approved fact. Existing fact text and provenance are immutable; the review action is audited.
- Employees can see approved facts and approved summaries for conversations they own. Owner/Admin can review company-wide pending items.
- No internet connector or external website can create, approve, or modify business memory. There is no automatic fact approval or automatic extraction of facts in this module.
- Conversation-sourced facts expire with their source conversation; manual facts expire within 365 days. Physical purge and user deletion/export controls remain separate required work before production.


## Physical deletion and expiry purge

- A conversation can be physically deleted by its creator (Employee) or by Owner/Admin. The operation removes messages, summaries, conversation-sourced facts, and correction descendants that depend on those facts.
- The application role has no direct DELETE grants. Deletion is performed by a tightly scoped SECURITY DEFINER function that checks the active member, company context, and creator/Owner/Admin rule.
- Owner/Admin can run the company expiry purge in batches of 1–500. It physically removes expired conversations, summaries, conversation facts, expired manual facts, and dependent corrections. Each operation writes an audit event containing counts only, never message or fact content.
- The purge endpoint is an on-demand batch operation. A scheduled worker still needs to invoke it regularly in the deployed environment; until that scheduler and operational monitoring exist, automatic daily erasure is not enabled.
