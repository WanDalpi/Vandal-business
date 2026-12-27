# VANDAL Responses API tool orchestration

**Status:** implementation foundation in PR #99. This adds a bounded Responses API function-call loop; the employee draft endpoint does not yet instantiate a company-specific broker.

## Execution model

1. The application creates a ToolBroker from the authenticated user's company, role and connected provider scopes.
2. The model receives only the broker's strict read-only function schemas.
3. Function calls are executed by the server-owned broker and an injected trusted executor.
4. Only sanitized, bounded function outputs are returned to the model.
5. The model produces its final response; a human still reviews any business draft.

## Privacy and bounds

- The orchestrator uses `store=false` for Responses API calls.
- It manually replays output items and matching `function_call_output` items instead of relying on server-side stored response state.
- The first model response is required to call a connected-app tool; later rounds may return a final answer.
- Parallel tool calls are disabled.
- The tool loop is limited to three rounds and the broker enforces its own per-request call budget.
- Tool errors are converted to generic orchestration errors; credentials and provider error bodies are never sent to the model.
- The Responses API SDK minimum is pinned to a version that includes `/v1/responses`.

## Not yet enabled in the live draft flow

The next step is a company-scoped executor that rechecks role, tenant, connection and scopes on every tool call, then passes its sanitized result to the broker. The existing draft-reply flow remains unchanged until that executor, source attribution and quality-review tests are complete.
