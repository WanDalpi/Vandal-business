# Deterministic offline reply templates

VANDAL can prepare a structured first-response draft when no generative AI key is configured. This is a fixed-template workflow, not a local language model. The runtime flag ` + "`VANDAL_AI_MODE=offline`" + ` disables generative provider calls even when a key is present; ` + "`VANDAL_AI_MODE=auto`" + ` uses OpenAI only when ` + "`OPENAI_API_KEY`" + ` is configured. Staging defaults to ` + "`offline`" + `.

## Supported languages

Reviewed templates are currently available in Polish, German, English, Turkish, Ukrainian and Arabic. Requests for another reply language fail with a validation response rather than silently returning a draft in the wrong language.

## Safety and evidence limits

- Templates are selected from the deterministic task category. They do not quote or interpret the customer's message.
- The templates do not invent company prices, stock, policy, availability, dates or legal outcomes.
- Complaint templates do not accept liability or promise a refund or compensation.
- Appointment templates explicitly state that no time has been booked or confirmed.
- Document templates require the document type, recipient, source data and authorization to be verified.
- Employee matters require an authorized reviewer and caution against sending sensitive data over an unsecured channel.
- Missing information and risk notes are returned for the operator.
- The response is marked `generation_mode=offline`; generated responses are marked `generation_mode=generative`.
- Every draft is stored with its company-scoped conversation and audit record, remains `pending_review`, and has `sent=false`.

Offline templates are intentionally conservative. They are starting points for an operator, not final customer advice. The operator must check the customer message, source records and the wording, edit it if necessary, and send it manually.
