# VANDAL CONNECT — read-only data search

**Status:** implementation in PR #97; not available in `main` until the dependent OAuth foundation and this PR are merged and deployed.

## API

`GET /api/companies/{company_id}/integrations/{connection_id}/search?kind=mail&q=...`

Supported query parameters:

- `kind=mail` or `kind=files`
- `q`: required, 1–200 characters
- `limit`: optional, defaults to 10 and is capped at 20

The caller must have the explicit company-admin capability `integration:data:read` (owner/admin in the initial release). The connection must belong to that same company and be in the connected state. The API checks the exact delegated read scope for the selected provider/capability before retrieving credentials.

## First read-only capabilities

| Provider | Mail | Files |
| --- | --- | --- |
| Google Workspace | Gmail search with subject, sender, date and short snippet | Drive filename search and file metadata |
| Microsoft 365 | Outlook message search with subject, sender, date and short preview | OneDrive root-folder metadata search (first 100 recent root items; subfolder traversal is not yet included) |

The API does not send mail, change files, create calendar events, sync entire mailboxes or expose provider tokens. Provider URLs are fixed in the backend; callers cannot supply arbitrary URLs.

## Token lifecycle

- Access and refresh tokens remain encrypted at rest.
- When the access token is near expiry, the backend refreshes it server-side and persists the new encrypted token material.
- Refresh responses are validated; provider errors are converted to generic API errors without exposing response bodies or tokens.
- The API never returns access tokens, refresh tokens, authorization codes or encrypted credential fields.

## Audit and privacy

Successful reads create an audit event with the company, actor, connection, provider, capability and result count. Search text, message content, file contents and tokens are not copied into audit details.

Returned mail fields are limited to metadata and short snippets. Returned file fields are limited to identifiers, names, MIME types, modification times and provider web links. The initial Microsoft 365 adapter searches the root folder's bounded metadata listing only; it does not yet traverse nested folders.

## Remaining work

- Add integration tests for company isolation and credential refresh against PostgreSQL RLS.
- Add a Connected Apps user interface and connect/disconnect status.
- Add the VANDAL Tool Broker so the AI employee can request these capabilities only through explicit schemas and company permissions.
- Add provider sandbox tests for Google and Microsoft tenants.
- Add provider grant revocation and key rotation before production release.
- Keep all write actions disabled until preview/approval, idempotency and audit gates are implemented.
