from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "project": "VANDAL BUSINESS",
        "status": "running",
        "version": "0.1.0",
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
