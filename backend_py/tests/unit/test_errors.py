from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.core.errors import AppError, register_exception_handlers
from app.routers.apps_mcp import router as mcp_router


class _SampleBody(BaseModel):
    count: int


def _build_errors_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(mcp_router)
    app.include_router(mcp_router, prefix="/api")

    @app.post("/validated")
    async def validated_endpoint(body: _SampleBody) -> dict[str, int]:
        return {"count": body.count}

    @app.get("/app-err")
    async def app_err_endpoint() -> None:
        raise AppError(403, "Forbidden", "Insufficient role permissions")

    return app


@pytest.mark.asyncio
async def test_validation_404_and_app_error_shapes() -> None:
    app = _build_errors_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        bad = await client.post("/validated", json={"count": "not-an-int"})
        assert bad.status_code == 400
        assert "error" in bad.json()
        assert isinstance(bad.json()["error"], str)

        missing = await client.get("/does-not-exist")
        assert missing.status_code == 404
        assert missing.json() == {"error": "Not Found"}

        app_err = await client.get("/app-err")
        assert app_err.status_code == 403
        assert app_err.json() == {"error": "Forbidden", "message": "Insufficient role permissions"}


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/mcp", "/apps/mcp", "/api/mcp", "/api/apps/mcp"])
async def test_mcp_paths_exempt_and_ignore_content_type(path: str) -> None:
    app = _build_errors_app()
    expected = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        malformed = await client.post(path, content=b"{bad json", headers={"Content-Type": "application/json"})
        assert malformed.status_code == 200
        assert malformed.json() == expected

        empty = await client.post(path, content=b"", headers={"Content-Type": "application/octet-stream"})
        assert empty.status_code == 200
        assert empty.json() == expected

        non_obj = await client.post(path, content=b"[]", headers={"Content-Type": "text/plain"})
        assert non_obj.status_code == 200
        assert non_obj.json() == expected

        octet_init = await client.post(
            path,
            content=b'{"jsonrpc":"2.0","id":7,"method":"initialize"}',
            headers={"Content-Type": "application/octet-stream"},
        )
        assert octet_init.status_code == 200
        assert octet_init.json()["result"]["serverInfo"]["name"] == "steadyai-mcp"

        octet_ping_unauth = await client.post(
            path,
            content=b'{"jsonrpc":"2.0","id":8,"method":"ping"}',
            headers={"Content-Type": "application/octet-stream"},
        )
        assert octet_ping_unauth.status_code == 401
        assert octet_ping_unauth.json() == {"error": "Missing bearer token"}
