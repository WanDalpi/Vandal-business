import json
from types import SimpleNamespace

from app.agent import employee


def test_employee_generation_disables_responses_storage(monkeypatch):
    captured = {}

    class FakeResponses:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                output_text=json.dumps(
                    {
                        "understanding": "Customer asks about an appointment.",
                        "suggested_reply": "Wir prüfen den Termin.",
                        "operator_note": "Termin intern bestätigen.",
                        "missing_information": ["Konkretes Datum"],
                        "risk_flags": [],
                    }
                )
            )

    class FakeOpenAI:
        def __init__(self, *, api_key):
            assert api_key == "test-openai-key"
            self.responses = FakeResponses()

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setattr(employee, "OpenAI", FakeOpenAI)

    draft = employee.create_employee_draft(
        customer_message="Wann kommt der Monteur?",
        customer_language="de",
        reply_language="de",
        operator_language="pl",
    )

    assert draft.suggested_reply == "Wir prüfen den Termin."
    assert captured["store"] is False
