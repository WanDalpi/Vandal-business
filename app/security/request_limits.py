"""Bound multipart upload request bodies before Starlette spools files to disk."""
from starlette.responses import JSONResponse

MAX_UPLOAD_REQUEST_BYTES = 11 * 1024 * 1024


class _UploadBodyTooLarge(Exception):
    pass


class UploadRequestBodyLimitMiddleware:
    """Enforce an upload-only body cap, including chunked requests without Content-Length."""

    def __init__(self, app, max_body_bytes: int = MAX_UPLOAD_REQUEST_BYTES):
        self.app = app
        self.max_body_bytes = max_body_bytes

    @staticmethod
    def _is_upload(scope) -> bool:
        if scope.get("type") != "http" or scope.get("method") != "POST":
            return False
        path = scope.get("path", "")
        return (
            path.endswith("/knowledge/documents/upload")
            or path.endswith("/knowledge/documents/versions/upload")
            or ("/knowledge/documents/" in path and path.endswith("/versions/upload"))
        )

    async def __call__(self, scope, receive, send):
        if not self._is_upload(scope):
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                content_length = int(raw_length)
            except (TypeError, ValueError):
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid request Content-Length."},
                )
                await response(scope, receive, send)
                return
            if content_length < 0:
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid request Content-Length."},
                )
                await response(scope, receive, send)
                return
            if content_length > self.max_body_bytes:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Upload request exceeds the permitted request-body size."},
                )
                await response(scope, receive, send)
                return

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise _UploadBodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _UploadBodyTooLarge:
            response = JSONResponse(
                status_code=413,
                content={"detail": "Upload request exceeds the permitted request-body size."},
            )
            await response(scope, receive, send)
