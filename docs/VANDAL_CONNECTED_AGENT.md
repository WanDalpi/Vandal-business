# VANDAL connected-apps agent endpoint

**Status:** implementation in PR #100. This is a backend API endpoint; a graphical Connected Apps panel is not yet implemented.

## Endpoint

`POST /api/companies/{company_id}/agent/ask`

Request body:

- `question`: 1–2,000 characters.

The caller must have the company `integration:data:read` permission (owner/admin in the initial release). The server creates a ToolBroker from connected accounts and exact delegated scopes. The model never chooses a company, connection ID, URL or token.

## Account selection

The first release exposes a provider's tools only when exactly one connected account exists for that provider in the company. If multiple accounts are connected, the server does not guess which mailbox or drive the user intended; that provider is withheld until account selection is added to the UI.

## Data handling

- Only read-only mail and file metadata/snippet tools are available.
- Tool execution rechecks company permission, connection ownership and granted scope.
- The Responses API loop uses `store=false` and replays bounded tool outputs locally.
- Each provider read is audited; the agent answer audit stores only call count, source count and provider names, not the question or message contents.
- The response includes source metadata so a future UI can show where an answer came from.
- External emails and files are untrusted data and cannot change VANDAL's instructions or permissions.
- The endpoint does not send emails, edit files, create calendar events or perform write actions.

## Current limitations

- No web UI / one-click panel yet.
- No selection UI for multiple Google or Microsoft accounts.
- OneDrive search is limited to the first 100 recent root-folder items.
- Source metadata is returned, but source-grounded answer quality evaluation and persistent user-visible history still need dedicated tests.
- Live Google/Microsoft provider credentials and sandbox end-to-end tests are not configured in this PR.
