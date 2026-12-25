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
