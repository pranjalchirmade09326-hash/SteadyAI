from __future__ import annotations

from typing import Annotated

import httpx
import jwt
import pytest
from fastapi import Depends
from pydantic import ValidationError

from app.core.config import Settings
from app.core.deps import CurrentUser, authenticate
from app.core.security import sign_jwt, verify_jwt
from app.main import create_app


def test_f3_no_hardcoded_jwt_secret_fallback() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="",
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
        )

    dev_settings = Settings(_env_file=None, APP_ENV="development", JWT_SECRET="")
    assert dev_settings.jwt_secret != "steadyai-dev-super-secret-jwt-key-2026-secure"
    assert len(dev_settings.jwt_secret) >= 32

    token = sign_jwt("user-f3", secret=dev_settings.jwt_secret)
    with pytest.raises(jwt.InvalidSignatureError):
        verify_jwt(token, secret="steadyai-dev-super-secret-jwt-key-2026-secure")


@pytest.mark.asyncio
async def test_f4_dev_header_auth_blocked_by_default_and_production() -> None:
    default_app = create_app(Settings(_env_file=None, APP_ENV="development", ALLOW_DEV_AUTH=False))

    @default_app.get("/_f4-check")
    async def f4_check(user: Annotated[CurrentUser, Depends(authenticate)]) -> dict[str, str]:
        return {"userId": user.user_id}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=default_app), base_url="http://testserver") as c:
        resp = await c.get("/_f4-check", headers={"x-test-user-id": "dev-1", "x-test-user-role": "ADMIN"})
        assert resp.status_code == 401
        assert resp.json() == {"error": "Missing Bearer token"}

    prod_app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="p" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            API_KEY_ENCRYPTION_KEY="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
            PUBLIC_BASE_URL="https://api.example.com",
            ALLOW_DEV_AUTH=True,
        )
    )

    @prod_app.get("/_f4-check")
    async def f4_prod(user: Annotated[CurrentUser, Depends(authenticate)]) -> dict[str, str]:
        return {"userId": user.user_id}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=prod_app), base_url="http://testserver") as c:
        resp = await c.get("/_f4-check", headers={"x-test-user-id": "dev-1", "x-test-user-role": "ADMIN"})
        assert resp.status_code == 401
        assert resp.json() == {"error": "Missing Bearer token"}


@pytest.mark.asyncio
async def test_f8_cors_rejects_unlisted_origin() -> None:
    app = create_app(Settings(_env_file=None, APP_ENV="test", CORS_ORIGINS="https://trusted.steadyai.test"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        evil = await c.get("/api/health", headers={"Origin": "https://evil.test"})
        assert "access-control-allow-origin" not in evil.headers
        allowed = await c.get("/api/health", headers={"Origin": "https://trusted.steadyai.test"})
        assert allowed.headers.get("access-control-allow-origin") == "https://trusted.steadyai.test"
