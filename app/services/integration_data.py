"""Bounded read-only provider adapters for VANDAL Connect.

Only fixed Google and Microsoft API origins and paths are used. Callers must
authorize the company and verify the corresponding delegated scope first.
"""
from __future__ import annotations

from urllib.parse import quote

import httpx


class IntegrationProviderError(RuntimeError):
    """A provider request failed without exposing provider response details."""


GOOGLE_API = "https://gmail.googleapis.com/gmail/v1"
GOOGLE_DRIVE_API = "https://www.googleapis.com/drive/v3"
MICROSOFT_GRAPH_API = "https://graph.microsoft.com/v1.0"


def _items(payload: object) -> list[dict]:
    if not isinstance(payload, dict):
        raise IntegrationProviderError("Invalid provider response.")
    values = payload.get("messages") or payload.get("files") or payload.get("value") or []
    if not isinstance(values, list):
        raise IntegrationProviderError("Invalid provider response.")
    return [item for item in values if isinstance(item, dict)]


async def search_provider_data(
    *,
    provider: str,
    access_token: str,
    kind: str,
    query: str,
    limit: int,
) -> list[dict]:
    """Search mail or file metadata; never accepts a caller-supplied URL."""
    if provider not in {"google", "microsoft"} or kind not in {"mail", "files"}:
        raise IntegrationProviderError("Unsupported integration capability.")

    headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
    timeout = httpx.Timeout(12.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            if provider == "google" and kind == "mail":
                response = await client.get(
                    f"{GOOGLE_API}/users/me/messages",
                    params={"q": query, "maxResults": limit},
                    headers=headers,
                )
                response.raise_for_status()
                messages = _items(response.json())
                results = []
                for item in messages[:limit]:
                    message_id = item.get("id")
                    if not isinstance(message_id, str) or not message_id:
                        continue
                    detail = await client.get(
                        f"{GOOGLE_API}/users/me/messages/{quote(message_id, safe='')}",
                        params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]},
                        headers=headers,
                    )
                    detail.raise_for_status()
                    payload = detail.json()
                    if not isinstance(payload, dict):
                        continue
                    payload_headers = payload.get("payload", {}).get("headers", [])
                    header_map = {
                        h.get("name", "").lower(): h.get("value", "")
                        for h in payload_headers if isinstance(h, dict)
                    } if isinstance(payload_headers, list) else {}
                    results.append({
                        "id": message_id,
                        "thread_id": item.get("threadId"),
                        "subject": header_map.get("subject", ""),
                        "from": header_map.get("from", ""),
                        "date": header_map.get("date", ""),
                        "snippet": payload.get("snippet", ""),
                    })
                return results

            if provider == "google" and kind == "files":
                escaped = query.replace("\\", "\\\\").replace("'", "\\'")
                response = await client.get(
                    f"{GOOGLE_DRIVE_API}/files",
                    params={
                        "q": f"trashed = false and name contains '{escaped}'",
                        "pageSize": limit,
                        "orderBy": "modifiedTime desc",
                        "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
                    },
                    headers=headers,
                )
                response.raise_for_status()
                return [
                    {
                        "id": item.get("id"),
                        "name": item.get("name", ""),
                        "mime_type": item.get("mimeType", ""),
                        "modified_at": item.get("modifiedTime"),
                        "web_url": item.get("webViewLink"),
                    }
                    for item in _items(response.json())[:limit]
                ]

            if provider == "microsoft" and kind == "mail":
                response = await client.get(
                    f"{MICROSOFT_GRAPH_API}/me/messages",
                    params={
                        "$top": limit,
                        "$select": "id,subject,from,receivedDateTime,bodyPreview,webLink",
                        "$search": f'"{query}"',
                    },
                    headers={**headers, "ConsistencyLevel": "eventual"},
                )
                response.raise_for_status()
                return [
                    {
                        "id": item.get("id"),
                        "subject": item.get("subject", ""),
                        "from": ((item.get("from") or {}).get("emailAddress") or {}).get("address", ""),
                        "date": item.get("receivedDateTime"),
                        "snippet": item.get("bodyPreview", ""),
                        "web_url": item.get("webLink"),
                    }
                    for item in _items(response.json())[:limit]
                ]

            escaped_query = query.replace("'", "''")
            response = await client.get(
                f"{MICROSOFT_GRAPH_API}/me/drive/root/search(q='{quote(escaped_query, safe='')}')",
                params={"$top": limit, "$select": "id,name,file,folder,lastModifiedDateTime,webUrl"},
                headers=headers,
            )
            response.raise_for_status()
            return [
                {
                    "id": item.get("id"),
                    "name": item.get("name", ""),
                    "mime_type": (item.get("file") or {}).get("mimeType", ""),
                    "modified_at": item.get("lastModifiedDateTime"),
                    "web_url": item.get("webUrl"),
                }
                for item in _items(response.json())[:limit]
            ]
    except (httpx.HTTPError, ValueError, TypeError):
        raise IntegrationProviderError("The connected provider could not complete the read request.") from None
