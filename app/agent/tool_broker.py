"""Policy-enforced, read-only tool broker for VANDAL's agent runtime.

The model sees only the allowlisted JSON schemas. It never receives OAuth
credentials or arbitrary HTTP/network capabilities. A trusted executor supplied
by the application performs the already-authorized company-scoped read.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any


class ToolBrokerError(RuntimeError):
    """A model-requested tool call was not allowed or could not be completed."""


@dataclass(frozen=True)
class ToolCapability:
    provider: str
    kind: str
    name: str
    description: str
    required_scope: str


@dataclass(frozen=True)
class ToolInvocation:
    provider: str
    kind: str
    query: str
    limit: int


TOOL_CAPABILITIES: tuple[ToolCapability, ...] = (
    ToolCapability(
        provider="google",
        kind="mail",
        name="search_google_mail",
        description="Search connected Gmail messages and return limited metadata and a short snippet.",
        required_scope="https://www.googleapis.com/auth/gmail.readonly",
    ),
    ToolCapability(
        provider="google",
        kind="files",
        name="search_google_drive_files",
        description="Search connected Google Drive filenames and return file metadata only.",
        required_scope="https://www.googleapis.com/auth/drive.metadata.readonly",
    ),
    ToolCapability(
        provider="microsoft",
        kind="mail",
        name="search_microsoft_mail",
        description="Search connected Outlook messages and return limited metadata and a short preview.",
        required_scope="Mail.Read",
    ),
    ToolCapability(
        provider="microsoft",
        kind="files",
        name="search_microsoft_drive_files",
        description="Search the connected OneDrive root-folder metadata listing.",
        required_scope="Files.Read",
    ),
)

_TOOL_BY_NAME = {tool.name: tool for tool in TOOL_CAPABILITIES}
_ALLOWED_RESULT_FIELDS: dict[str, frozenset[str]] = {
    "mail": frozenset({"id", "thread_id", "subject", "from", "date", "snippet", "web_url"}),
    "files": frozenset({"id", "name", "mime_type", "modified_at", "web_url"}),
}
_FIELD_LIMITS = {"snippet": 1000, "web_url": 2048}


def available_capabilities(
    connections: Iterable[Mapping[str, Any]],
) -> set[tuple[str, str]]:
    """Derive capabilities only from server-loaded connected rows and granted scopes."""
    available: set[tuple[str, str]] = set()
    for connection in connections:
        provider = connection.get("provider")
        status = connection.get("status")
        scopes = connection.get("granted_scopes")
        if status != "connected" or not isinstance(scopes, (list, tuple, set)):
            continue
        granted = {scope for scope in scopes if isinstance(scope, str)}
        for tool in TOOL_CAPABILITIES:
            if tool.provider == provider and tool.required_scope in granted:
                available.add((tool.provider, tool.kind))
    return available


def build_tool_definitions(
    capabilities: Iterable[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Return strict function schemas for the currently authorized read capabilities."""
    enabled = set(capabilities)
    definitions = []
    for tool in TOOL_CAPABILITIES:
        if (tool.provider, tool.kind) not in enabled:
            continue
        definitions.append({
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 200},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["query", "limit"],
                "additionalProperties": False,
            },
        })
    return definitions


def validate_tool_arguments(name: str, arguments: str | Mapping[str, Any]) -> ToolInvocation:
    tool = _TOOL_BY_NAME.get(name)
    if tool is None:
        raise ToolBrokerError("The requested tool is not available.")
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except (json.JSONDecodeError, TypeError):
            raise ToolBrokerError("The tool arguments are invalid.") from None
    else:
        parsed = arguments
    if not isinstance(parsed, Mapping) or set(parsed) != {"query", "limit"}:
        raise ToolBrokerError("The tool arguments do not match the allowed schema.")
    query = parsed.get("query")
    limit = parsed.get("limit")
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ToolBrokerError("The search query is invalid.")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 10:
        raise ToolBrokerError("The requested result limit is invalid.")
    return ToolInvocation(
        provider=tool.provider,
        kind=tool.kind,
        query=query.strip(),
        limit=limit,
    )


def _sanitize_result(provider: str, kind: str, result: object, limit: int) -> dict[str, Any]:
    if not isinstance(result, Mapping):
        raise ToolBrokerError("The connected application returned an invalid result.")
    raw_items = result.get("items")
    if not isinstance(raw_items, list):
        raise ToolBrokerError("The connected application returned an invalid result.")
    allowed = _ALLOWED_RESULT_FIELDS[kind]
    items: list[dict[str, str | None]] = []
    for raw in raw_items[:limit]:
        if not isinstance(raw, Mapping):
            continue
        item: dict[str, str | None] = {}
        for field in allowed:
            value = raw.get(field)
            if value is None:
                continue
            if not isinstance(value, str):
                continue
            max_length = _FIELD_LIMITS.get(field, 500)
            item[field] = value[:max_length]
        items.append(item)
    return {"provider": provider, "kind": kind, "items": items}


class ToolBroker:
    """Small per-request execution budget around an injected trusted executor."""

    def __init__(
        self,
        *,
        capabilities: Iterable[tuple[str, str]],
        executor: Callable[[ToolInvocation], Awaitable[Mapping[str, Any]]],
        max_calls: int = 3,
    ) -> None:
        if not 1 <= max_calls <= 5:
            raise ValueError("max_calls must be between 1 and 5.")
        self._capabilities = set(capabilities)
        self._executor = executor
        self._max_calls = max_calls
        self._calls = 0

    @property
    def definitions(self) -> list[dict[str, Any]]:
        return build_tool_definitions(self._capabilities)

    async def execute(self, name: str, arguments: str | Mapping[str, Any]) -> dict[str, Any]:
        invocation = validate_tool_arguments(name, arguments)
        if (invocation.provider, invocation.kind) not in self._capabilities:
            raise ToolBrokerError("The requested capability is not connected for this company.")
        if self._calls >= self._max_calls:
            raise ToolBrokerError("The agent tool-call budget has been reached.")
        self._calls += 1
        try:
            result = await self._executor(invocation)
            return _sanitize_result(invocation.provider, invocation.kind, result, invocation.limit)
        except ToolBrokerError:
            raise
        except Exception:
            raise ToolBrokerError("The connected application could not complete the request.") from None
