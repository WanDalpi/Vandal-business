import asyncio
import json

import pytest

from app.agent.tool_broker import (
    ToolBroker,
    ToolBrokerError,
    available_capabilities,
    build_tool_definitions,
    validate_tool_arguments,
)


def test_available_capabilities_require_connected_status_and_exact_scope():
    connections = [
        {
            "provider": "google",
            "status": "connected",
            "granted_scopes": [
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        },
        {
            "provider": "microsoft",
            "status": "disconnected",
            "granted_scopes": ["Mail.Read", "Files.Read"],
        },
        {
            "provider": "microsoft",
            "status": "connected",
            "granted_scopes": ["Mail.Read"],
        },
    ]

    assert available_capabilities(connections) == {
        ("google", "mail"),
        ("microsoft", "mail"),
    }


def test_tool_definitions_expose_only_connected_read_capabilities():
    definitions = build_tool_definitions({("google", "mail")})

    assert len(definitions) == 1
    assert definitions[0]["name"] == "search_google_mail"
    assert definitions[0]["strict"] is True
    assert definitions[0]["parameters"]["additionalProperties"] is False
    assert definitions[0]["parameters"]["required"] == ["query", "limit"]


def test_tool_arguments_reject_unknown_tools_and_extra_fields():
    with pytest.raises(ToolBrokerError):
        validate_tool_arguments("send_email", {"query": "invoice", "limit": 5})
    with pytest.raises(ToolBrokerError):
        validate_tool_arguments(
            "search_google_mail",
            {"query": "invoice", "limit": 5, "to": "attacker@example.test"},
        )
    with pytest.raises(ToolBrokerError):
        validate_tool_arguments(
            "search_google_mail",
            {"query": "invoice", "limit": True},
        )


def test_tool_arguments_accept_only_bounded_search_requests():
    call = validate_tool_arguments(
        "search_google_mail",
        json.dumps({"query": "  invoice  ", "limit": 5}),
    )

    assert call.provider == "google"
    assert call.kind == "mail"
    assert call.query == "invoice"
    assert call.limit == 5


def test_broker_sanitizes_results_and_never_returns_credentials():
    async def executor(call):
        assert call.provider == "google"
        return {
            "items": [{
                "id": "message-1",
                "subject": "Invoice",
                "snippet": "x" * 2000,
                "access_token": "must-never-leave-the-broker",
                "raw_body": "unbounded private body",
            }],
            "refresh_token": "must-never-leave-the-broker",
        }

    broker = ToolBroker(
        capabilities={("google", "mail")},
        executor=executor,
    )
    result = asyncio.run(
        broker.execute(
            "search_google_mail",
            {"query": "invoice", "limit": 5},
        )
    )

    assert result["provider"] == "google"
    assert len(result["items"][0]["snippet"]) == 1000
    assert "access_token" not in result["items"][0]
    assert "raw_body" not in result["items"][0]
    assert "refresh_token" not in result


def test_broker_enforces_company_capability_and_call_budget():
    calls = []

    async def executor(call):
        calls.append(call)
        return {"items": [{"id": "one"}]}

    broker = ToolBroker(
        capabilities={("google", "mail")},
        executor=executor,
        max_calls=1,
    )

    with pytest.raises(ToolBrokerError):
        asyncio.run(
            broker.execute(
                "search_microsoft_mail",
                {"query": "invoice", "limit": 5},
            )
        )

    result = asyncio.run(
        broker.execute(
            "search_google_mail",
            {"query": "invoice", "limit": 5},
        )
    )
    assert result["items"] == [{"id": "one"}]

    with pytest.raises(ToolBrokerError):
        asyncio.run(
            broker.execute(
                "search_google_mail",
                {"query": "another", "limit": 5},
            )
        )
    assert len(calls) == 1
