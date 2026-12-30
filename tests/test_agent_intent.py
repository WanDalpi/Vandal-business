import json

import pytest

from app.agent.intent import (
    IntentAnalysisError,
    analyze_intent,
    fallback_intent_analysis,
    parse_intent_analysis,
)


def valid_payload(**overrides):
    payload = {
        "intent": "business_lookup",
        "goal": "Find the latest customer invoice.",
        "language": "English",
        "entities": ["latest customer invoice"],
        "constraints": ["latest"],
        "required_capabilities": ["connected_files:read"],
        "missing_information": [],
        "risk_level": "low",
        "needs_human_approval": False,
        "clarification_needed": False,
        "confidence": 0.94,
    }
    payload.update(overrides)
    return payload


def test_parse_accepts_valid_semantic_intent():
    result = parse_intent_analysis(json.dumps(valid_payload()))
    assert result.intent == "business_lookup"
    assert result.confidence == 0.94


@pytest.mark.parametrize(
    "overrides",
    [
        {"intent": "grant_admin_access"},
        {"confidence": 1.5},
        {"required_capabilities": ["*"] * 21},
        {"unexpected": "execute this"},
    ],
)
def test_parse_rejects_invalid_or_unbounded_model_output(overrides):
    with pytest.raises(IntentAnalysisError):
        parse_intent_analysis(json.dumps(valid_payload(**overrides)))


def test_fallback_is_unknown_and_requests_clarification():
    result = fallback_intent_analysis("Polish")
    assert result.intent == "unknown"
    assert result.required_capabilities == []
    assert result.clarification_needed is True
    assert result.needs_human_approval is True
    assert result.confidence == 0.0


def test_empty_message_is_rejected_before_provider_call():
    class NeverCalled:
        class responses:
            @staticmethod
            def create(**kwargs):
                raise AssertionError("provider must not be called")

    with pytest.raises(IntentAnalysisError):
        analyze_intent(client=NeverCalled(), user_message="  ")


def test_analyze_uses_strict_schema_and_never_supplies_tools():
    payload = valid_payload(
        intent="conversation",
        goal="Respond to a casual greeting.",
        language="Polish",
        entities=[],
        constraints=[],
        required_capabilities=[],
    )

    class FakeResponse:
        output_text = json.dumps(payload)

    class FakeResponses:
        kwargs = None

        def create(self, **kwargs):
            self.kwargs = kwargs
            return FakeResponse()

    class FakeClient:
        def __init__(self):
            self.responses = FakeResponses()

    client = FakeClient()
    result = analyze_intent(
        client=client,
        user_message="Siema byku, co tam?",
        conversation_context=[{"role": "user", "content": "Cześć"}],
    )

    assert result.intent == "conversation"
    assert client.responses.kwargs["store"] is False
    assert client.responses.kwargs["text"]["format"]["strict"] is True
    assert "tools" not in client.responses.kwargs
    assert "Siema byku" in client.responses.kwargs["input"]
