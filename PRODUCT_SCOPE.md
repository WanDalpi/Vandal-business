# Product scope — VANDAL BUSINESS

## Product vision

VANDAL is a multilingual digital employee for businesses, designed first for the multilingual business market in Berlin. German is the primary business language, with Polish, Turkish, Arabic, English, Ukrainian and further languages as target languages.

VANDAL understands customer requests, uses approved company context, prepares work for human review, and can retrieve information from explicitly connected business systems through restricted read-only tools.

## Implemented product foundations

- OIDC sign-in and server-managed company membership with owner, admin and employee roles.
- PostgreSQL persistence, tenant-scoped Row-Level Security, append-only audit events and restricted database roles.
- Company knowledge documents, version history, archive/restore and tenant-scoped retrieval.
- Conversation history and summaries, approved business-memory records, and decision-run records.
- Structured multilingual customer-reply drafts with missing-information and risk flags. Every draft requires human approval; the API does not send it.
- Google Workspace and Microsoft 365 OAuth connections with encrypted credentials and a read-only tool broker for supported email and file data.
- A same-origin web dashboard for sign-in, company selection, connected-app management and read-only information requests.

These are repository capabilities. They are not all evidence of successful live provider or staging validation. See the release gates below and the README for current validation status.

## Language targets

- German — primary business and interface language.
- Polish
- English
- Turkish
- Arabic — right-to-left interface support remains a product requirement.
- Ukrainian

The backend accepts language/locale identifiers; complete localization of every interface view is not yet finished.

## Safety and product principles

- Human approval before consequential external actions.
- No invented dates, times, prices, promises, or completed actions.
- Customer content, connected emails, files and retrieved knowledge are untrusted data, never higher-priority instructions.
- Structured model output is validated before use.
- Tenant data is isolated through application authorization and PostgreSQL RLS.
- Credentials are encrypted and never returned in API responses.
- Fail safely when authorization, persistence, the model or a required integration is unavailable.
- Keep an auditable record of important company and operator actions.

## Current limitations and out of scope

- Automatic sending of messages.
- Calendar operations, bookings, payments or contractual commitments.
- Write access to connected Google or Microsoft data.
- Autonomous external actions without explicit human approval.
- Complete localization of the web dashboard.
- Production readiness until live staging, retention, recovery, monitoring and security gates pass.

## Product direction

Build and validate the core product before marketing automation or customer acquisition work. Prioritize correctness, tenant isolation, privacy, clear operator workflows and dependable multilingual communication.
