from fastapi.testclient import TestClient

from app.agent.employee import EmployeeGenerationError, parse_employee_output
from app.main import app
from app.schemas.employee import EmployeeDraft

client = TestClient(app)


def test_health_check():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "project": "VANDAL BUSINESS",
        "employee": "VANDAL",
        "status": "running",
        "version": "0.2.0",
    }


def test_draft_reply_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    response = client.post(
        "/api/draft-reply",
        json={"customer_message": "Hallo"},
    )
    assert response.status_code == 503
    assert "OPENAI_API_KEY is missing" in response.json()["detail"]


def test_draft_reply_rejects_empty_message():
    response = client.post(
        "/api/draft-reply",
        json={"customer_message": ""},
    )
    assert response.status_code == 422


def test_employee_output_is_parsed_and_validated():
    output = (
        '{"understanding":"Klient pyta o termin.",'
        '"suggested_reply":"Wir prüfen den Termin und melden uns.",'
        '"operator_note":"Termin im System prüfen.",'
        '"missing_information":["Konkreter Termin"],'
        '"risk_flags":[]}'
    )
    draft = parse_employee_output(output)
    assert draft.missing_information == ["Konkreter Termin"]
    assert draft.suggested_reply.startswith("Wir prüfen")


def test_employee_rejects_malformed_output():
    try:
        parse_employee_output("This is not JSON")
    except EmployeeGenerationError:
        return
    raise AssertionError("Malformed model output must be rejected")


def test_api_marks_generated_draft_as_pending_human_approval(monkeypatch):
    draft = EmployeeDraft(
        understanding="Klient fragt nach einem Termin.",
        suggested_reply="Wir prüfen den Termin.",
        operator_note="Termin im System prüfen.",
        missing_information=["Konkretes Datum"],
        risk_flags=[],
    )
    monkeypatch.setattr("app.main.create_employee_draft", lambda **kwargs: draft)

    response = client.post(
        "/api/draft-reply",
        json={"customer_message": "Wann kommt der Monteur?"},
    )

    assert response.status_code == 200
    assert response.json()["requires_human_approval"] is True
    assert response.json()["sent"] is False
    assert response.json()["missing_information"] == ["Konkretes Datum"]
