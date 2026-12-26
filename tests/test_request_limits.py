import asyncio

import httpx
import pytest
from fastapi import FastAPI, Request

from app.security.request_limits import UploadRequestBodyLimitMiddleware


def _app(max_body_bytes=10):
    app = FastAPI()
    app.add_middleware(UploadRequestBodyLimitMiddleware, max_body_bytes=max_body_bytes)

    @app.post("/api/companies/test/knowledge/documents/upload")
    async def upload(request: Request):
        return {"size": len(await request.body())}

    @app.post("/api/companies/test/knowledge/documents/doc/versions/upload")
    async def upload_version(request: Request):
        return {"size": len(await request.body())}

    @app.post("/api/companies/test/other")
    async def other(request: Request):
        return {"size": len(await request.body())}

    return app


def test_upload_middleware_rejects_content_length_over_limit():
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_app()),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/companies/test/knowledge/documents/upload",
                content=b"x" * 11,
            )
        assert response.status_code == 413

    asyncio.run(run())


def test_upload_middleware_rejects_chunked_body_without_content_length():
    async def body():
        yield b"x" * 6
        yield b"x" * 5

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_app()),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/companies/test/knowledge/documents/doc/versions/upload",
                content=body(),
            )
        assert response.status_code == 413

    asyncio.run(run())


def test_upload_middleware_allows_body_within_limit():
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_app()),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/companies/test/knowledge/documents/upload",
                content=b"1234567890",
            )
        assert response.status_code == 200
        assert response.json()["size"] == 10

    asyncio.run(run())


def test_upload_middleware_does_not_limit_unrelated_api_requests():
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_app()),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/companies/test/other",
                content=b"x" * 100,
            )
        assert response.status_code == 200
        assert response.json()["size"] == 100

    asyncio.run(run())
