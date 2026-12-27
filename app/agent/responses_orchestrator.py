"""Bounded OpenAI Responses API tool loop for VANDAL.

The caller supplies a server-created ToolBroker. Tool results are replayed as
input items with store=False so connected mail/file data is not persisted as
server-side Responses state.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.agent.tool_broker import ToolBroker, ToolBrokerError


class AgentOrchestrationError(RuntimeError):
    """The model/tool loop could not safely complete."""


@dataclass(frozen=True)
class AgentToolRunResult:
    output_text: str
    tool_results: tuple[dict[str, Any], ...]
    tool_call_count: int


def _serialize_output_items(items: object) -> list[dict[str, Any]]:
    if not isinstance(items, (list, tuple)):
        raise AgentOrchestrationError("The model returned an invalid output sequence.")
    serialized: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, Mapping):
            value = dict(item)
        elif hasattr(item, "model_dump"):
            value = item.model_dump(exclude_none=True)
        else:
            raise AgentOrchestrationError("The model returned an unsupported output item.")
        if not isinstance(value, dict) or not isinstance(value.get("type"), str):
            raise AgentOrchestrationError("The model returned an invalid output item.")
        serialized.append(value)
    return serialized


def run_with_read_tools(
    *,
    client: Any,
    model: str,
    instructions: str,
    user_input: str,
    broker: ToolBroker,
    text_format: Mapping[str, Any] | None = None,
    max_tool_rounds: int = 3,
) -> AgentToolRunResult:
    """Run a bounded Responses API function-call loop with a server-owned broker."""
    if not 1 <= max_tool_rounds <= 3:
        raise ValueError("max_tool_rounds must be between 1 and 3.")
    tools = broker.definitions
    if not tools:
        raise AgentOrchestrationError("No authorized connected-app tools are available.")
    if not isinstance(user_input, str) or not user_input.strip():
        raise ValueError("user_input must be a non-empty string.")

    request_input: list[dict[str, Any]] = [
        {"role": "user", "content": user_input}
    ]
    request_args: dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": request_input,
        "tools": tools,
        "tool_choice": "required",
        "parallel_tool_calls": False,
        "store": False,
    }
    if text_format is not None:
        request_args["text"] = dict(text_format)

    try:
        response = client.responses.create(**request_args)
        tool_results: list[dict[str, Any]] = []
        tool_call_count = 0

        for round_index in range(max_tool_rounds + 1):
            output_items = _serialize_output_items(getattr(response, "output", []))
            function_calls = [
                item for item in output_items if item.get("type") == "function_call"
            ]
            if not function_calls:
                output_text = getattr(response, "output_text", None)
                if not isinstance(output_text, str) or not output_text.strip():
                    raise AgentOrchestrationError("The model returned no final text.")
                return AgentToolRunResult(
                    output_text=output_text,
                    tool_results=tuple(tool_results),
                    tool_call_count=tool_call_count,
                )
            if round_index >= max_tool_rounds:
                raise AgentOrchestrationError("The model exceeded the tool-call round limit.")

            request_input.extend(output_items)
            tool_outputs = []
            for call in function_calls:
                name = call.get("name")
                arguments = call.get("arguments")
                call_id = call.get("call_id")
                if not isinstance(name, str) or not isinstance(call_id, str) or not call_id:
                    raise AgentOrchestrationError("The model returned an invalid function call.")
                result = asyncio.run(broker.execute(name, arguments))
                tool_results.append(result)
                tool_call_count += 1
                tool_outputs.append({
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                })

            request_input.extend(tool_outputs)
            request_args["input"] = request_input
            request_args["tool_choice"] = "auto"
            response = client.responses.create(**request_args)

    except ToolBrokerError:
        raise AgentOrchestrationError("A requested connected-app action was not permitted.") from None
    except AgentOrchestrationError:
        raise
    except Exception:
        raise AgentOrchestrationError("The model/tool orchestration could not complete safely.") from None

    raise AgentOrchestrationError("The model/tool orchestration ended unexpectedly.")
