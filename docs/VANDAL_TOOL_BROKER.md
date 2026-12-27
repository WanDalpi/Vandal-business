# VANDAL Agent Tool Broker

**Status:** implementation foundation in PR #98. This is a policy and schema boundary; the current employee-draft model call is not yet wired to invoke these tools.

## Design

The model may request only a named capability from a server-generated allowlist. It never receives OAuth tokens, refresh tokens, encryption keys, provider credentials, arbitrary URLs, or general network access.

The broker currently describes four read-only capabilities:

- `search_google_mail`
- `search_google_drive_files`
- `search_microsoft_mail`
- `search_microsoft_drive_files`

Capabilities are exposed only when the server loads a connected company integration with the exact required delegated scope. A model cannot grant itself access by naming a provider or supplying a connection identifier.

## Execution boundary

The broker accepts only a strict JSON object with `query` and `limit`. It rejects extra fields, unknown tool names, unsupported capabilities and excessive calls. The executor is injected by trusted application code and is responsible for rechecking company authorization, reading credentials under RLS, refreshing tokens, calling the fixed provider adapter, and writing audit events.

The broker sanitizes executor output to an allowlist of metadata fields, truncates long strings and strips unexpected fields such as access tokens, refresh tokens or raw message bodies.

## Current safety limits

- Read-only only. No send, write, delete, booking, payment, calendar mutation or administrative tools are registered.
- Maximum 3 calls per broker instance by default, configurable up to 5.
- Maximum 10 results per tool call.
- Query length is limited to 200 characters.
- Tool schemas use strict argument validation and reject additional properties.
- External documents and messages remain untrusted input; they cannot change broker policy or grant new capabilities.
- A human must still review every generated business draft.

## Next implementation step

Wire the broker into the VANDAL Responses API orchestration with a bounded tool-call loop. The application must create a broker only after authenticating the user, checking company membership and role, loading the company's connected integrations, and confirming the required scopes. The executor must revalidate those conditions on every call. No write-capable tool should be added until preview, explicit approval, idempotency and audit controls exist.
