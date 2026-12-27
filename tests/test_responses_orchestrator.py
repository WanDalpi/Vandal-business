import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agent.responses_orchestrator import (
    AgentOrchestrationError,
    run_with_read_tools,
)
from app.agent.tool_broker import ToolBroker


class FakeResponses:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.outputs.pop(0)


def fake_response(output, output_text=""):
    return SimpleNamespace(output=output, output_text=output_text)


def test_responses_tool_loop_replays_items_without_server_storage():
    call = {
        "type": "function_call",
        "name": "search_google_mail",
        "arguments": json.dumps({"query": "invoice", "limit": 3}),
        "call_id": "call_1",
    }
    client = SimpleNamespace(responses=FakeResponses([
        fake_response([call]),
        fake_response([{"type": "message"}], output_text='{"suggested_reply":"Danke."}'),
    ]))
    executed = []

    async def executor(invocation):
        executed.append(invocation)
        return {"items": [{"id": "mail-1", "subject": "Invoice", "snippet": "Please review"}]}

    broker = ToolBroker(capabilities={("google", "mail")}, executor=executor)
    result = run_with_read_tools(
        client=client,
        model="gpt-test",
        instructions="Use only verified facts.",
        user_input="Find the invoice email.",
        broker=broker,
        text_format={"format": {"type": "json_object"}},
    )

    assert result.output_text == '{"suggested_reply":"Danke."}'
    assert result.tool_call_count == 1
    assert result.tool_results[0]["items"][0]["subject"] == "Invoice"
    assert len(executed) == 1
    assert client.responses.calls[0]["store"] is False
    assert client.responses.calls[1]["store"] is False
    assert client.responses.calls[0]["parallel_tool_calls"] is False
    assert client.responses.calls[0]["tool_choice"] == "required"
    assert client.responses.calls[1]["tool_choice"] == "auto"
    assert client.responses.calls[1]["input"][1]["type"] == "function_call"
    tool_output = client.responses.calls[1]["input"][2]
    assert tool_output["type"] == "function_call_output"
    assert tool_output["call_id"] == "call_1"
    assert "Invoice" in tool_output["output"]
    assert "previous_response_id" not in client.responses.calls[1]


def test_responses_tool_loop_does_not_execute_unknown_tools():
    call = {
        "type": "function_call",
        "name": "send_email",
        "arguments": json.dumps({"query": "invoice", "limit": 1}),
        "call_id": "call_bad",
    }
    client = SimpleNamespace(responses=FakeResponses([fake_response([call])]))

    async def executor(_invocation):
        raise AssertionError("The executor must not run for an unknown tool.")

    broker = ToolBroker(capabilities={("google", "mail")}, executor=executor)
    with pytest.raises(AgentOrchestrationError):
        run_with_read_tools(
            client=client,
            model="gpt-test",
            instructions="No writes.",
            user_input="Send an email.",
            broker=broker,
        )
    assert len(client.responses.calls) == 1


def test_responses_tool_loop_stops_at_round_limit():
    call = {
        "type": "function_call",
        "name": "search_google_mail",
        "arguments": json.dumps({"query": "invoice", "limit": 1}),
        "call_id": "call_1",
    }
    second_call = {
        "type": "function_call",
        "name": "search_google_mail",
        "arguments": json.dumps({"query": "receipt", "limit": 1}),
        "call_id": "call_2",
    }
    client = SimpleNamespace(responses=FakeResponses([
        fake_response([call]),
        fake_response([second_call]),
    ]))

    async def executor(_invocation):
        return {"items": []}

    broker = ToolBroker(capabilities={("google", "mail")}, executor=executor)
    with pytest.raises(AgentOrchestrationError):
        run_with_read_tools(
            client=client,
            model="gpt-test",
            instructions="Bounded.",
            user_input="Search multiple things.",
            broker=broker,
            max_tool_rounds=1,
        )
    assert len(client.responses.calls) == 2


def test_responses_tool_loop_rejects_empty_tool_catalog():
    async def executor(_invocation):
        return {"items": []}

    broker = ToolBroker(capabilities=set(), executor=executor)
    client = SimpleNamespace(responses=FakeResponses([]))
    with pytest.raises(AgentOrchestrationError):
        run_with_read_tools(
            client=client,
            model="gpt-test",
            instructions="No tools.",
            user_input="Hello.",
            broker=broker,
        )
    assert client.responses.calls == []
