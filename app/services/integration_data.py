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
                    message_payload = payload.get("payload")
                    payload_headers = message_payload.get("headers", []) if isinstance(message_payload, dict) else []
                    header_map = {}
                    if isinstance(payload_headers, list):
                        for header in payload_headers:
                            if not isinstance(header, dict):
                                continue
                            header_name = header.get("name")
                            header_value = header.get("value")
                            if isinstance(header_name, str) and isinstance(header_value, str):
                                header_map[header_name.lower()] = header_value[:500]
                    snippet = payload.get("snippet")
                    results.append({
                        "id": message_id,
                        "thread_id": item.get("threadId") if isinstance(item.get("threadId"), str) else None,
                        "subject": header_map.get("subject", ""),
                        "from": header_map.get("from", ""),
                        "date": header_map.get("date", ""),
                        "snippet": snippet[:1000] if isinstance(snippet, str) else "",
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
                        "name": item.get("name", "")[:500] if isinstance(item.get("name"), str) else "",
                        "mime_type": item.get("mimeType", ""),
                        "modified_at": item.get("modifiedTime"),
                        "web_url": item.get("webViewLink")[:2048] if isinstance(item.get("webViewLink"), str) else None,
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
                        "subject": item.get("subject", "")[:500] if isinstance(item.get("subject"), str) else "",
                        "from": ((item.get("from") or {}).get("emailAddress") or {}).get("address", ""),
                        "date": item.get("receivedDateTime"),
                        "snippet": item.get("bodyPreview", "")[:1000] if isinstance(item.get("bodyPreview"), str) else "",
                        "web_url": item.get("webLink")[:2048] if isinstance(item.get("webLink"), str) else None,
                    }
                    for item in _items(response.json())[:limit]
                ]

            # Keep the request path fixed: never place user search text in a URL path.
            # The first release searches a bounded list of root-folder metadata.
            response = await client.get(
                f"{MICROSOFT_GRAPH_API}/me/drive/root/children",
                params={
                    "$top": 100,
                    "$select": "id,name,file,folder,lastModifiedDateTime,webUrl",
                    "$orderby": "lastModifiedDateTime desc",
                },
                headers=headers,
            )
            response.raise_for_status()
            needle = query.casefold()
            matches = []
            for item in _items(response.json()):
                name = item.get("name")
                if not isinstance(name, str) or needle not in name.casefold():
                    continue
                matches.append({
                    "id": item.get("id"),
                    "name": name[:500],
                    "mime_type": (item.get("file") or {}).get("mimeType", ""),
                    "modified_at": item.get("lastModifiedDateTime"),
                    "web_url": item.get("webUrl")[:2048] if isinstance(item.get("webUrl"), str) else None,
                })
                if len(matches) >= limit:
                    break
            return matches
    except (httpx.HTTPError, ValueError, TypeError):
        raise IntegrationProviderError("The connected provider could not complete the read request.") from None
