import httpx
import pytest

from app.services import integration_data


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("provider error", request=None, response=None)

    def json(self):
        return self.payload


class FakeAsyncClient:
    responses = []
    calls = []

    def __init__(self, *args, **kwargs):
        self.responses = list(type(self).responses)
        type(self).calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, *, params=None, headers=None):
        type(self).calls.append((url, params, headers))
        return self.responses.pop(0)


@pytest.mark.asyncio
async def test_google_mail_search_returns_only_bounded_message_metadata(monkeypatch):
    FakeAsyncClient.responses = [
        FakeResponse({"messages": [{"id": "message/one", "threadId": "thread-1"}]}),
        FakeResponse({
            "id": "message/one",
            "snippet": "Appointment confirmation",
            "payload": {"headers": [
                {"name": "Subject", "value": "Termin"},
                {"name": "From", "value": "office@example.test"},
                {"name": "Date", "value": "Sat, 27 Dec 2026 10:00:00 +0100"},
            ]},
        }),
    ]
    monkeypatch.setattr(integration_data.httpx, "AsyncClient", FakeAsyncClient)

    items = await integration_data.search_provider_data(
        provider="google", access_token="secret-token", kind="mail", query="Termin", limit=5
    )

    assert items == [{
        "id": "message/one",
        "thread_id": "thread-1",
        "subject": "Termin",
        "from": "office@example.test",
        "date": "Sat, 27 Dec 2026 10:00:00 +0100",
        "snippet": "Appointment confirmation",
    }]
    assert "message%2Fone" in FakeAsyncClient.calls[1][0]
    assert all(call[2]["Authorization"] == "Bearer secret-token" for call in FakeAsyncClient.calls)


@pytest.mark.asyncio
async def test_microsoft_file_search_uses_fixed_graph_origin_and_limits(monkeypatch):
    FakeAsyncClient.responses = [FakeResponse({"value": [{
        "id": "file-1",
        "name": "Invoice.pdf",
        "file": {"mimeType": "application/pdf"},
        "lastModifiedDateTime": "2026-12-27T09:00:00Z",
        "webUrl": "https://tenant.example/file-1",
    }]})]
    monkeypatch.setattr(integration_data.httpx, "AsyncClient", FakeAsyncClient)

    items = await integration_data.search_provider_data(
        provider="microsoft", access_token="secret-token", kind="files", query="Invoice", limit=7
    )

    assert items[0]["name"] == "Invoice.pdf"
    assert items[0]["mime_type"] == "application/pdf"
    url, params, _headers = FakeAsyncClient.calls[0]
    assert url.startswith("https://graph.microsoft.com/v1.0/")
    assert params["$top"] == 7


@pytest.mark.asyncio
async def test_provider_errors_are_sanitized(monkeypatch):
    FakeAsyncClient.responses = [FakeResponse({"error": "secret provider detail"}, status_code=503)]
    monkeypatch.setattr(integration_data.httpx, "AsyncClient", FakeAsyncClient)

    with pytest.raises(integration_data.IntegrationProviderError) as error:
        await integration_data.search_provider_data(
            provider="google", access_token="secret-token", kind="files", query="Invoice", limit=3
        )

    assert "secret provider detail" not in str(error.value)
    assert "secret-token" not in str(error.value)


def test_provider_adapter_rejects_unsupported_capabilities():
    with pytest.raises(integration_data.IntegrationProviderError):
        import asyncio
        asyncio.run(integration_data.search_provider_data(
            provider="unknown", access_token="x", kind="mail", query="x", limit=1
        ))
