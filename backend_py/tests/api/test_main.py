from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app
from app.schemas.common import CamelModel


@pytest.mark.asyncio
async def test_root_health_and_lifespan_http_client() -> None:
    app = create_app(Settings(_env_file=None, APP_ENV="test"))
    async with app.router.lifespan_context(app):
        client_obj = getattr(app.state, "http_client", None)
        assert isinstance(client_obj, httpx.AsyncClient)
        assert client_obj.timeout == httpx.Timeout(None)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            root = await client.get("/")
            assert root.status_code == 200
            assert root.json() == {"status": "ok", "message": "SteadyAI Backend is running"}

            health = await client.get("/api/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}

    assert client_obj.is_closed is True


@pytest.mark.asyncio
async def test_cors_allowlist_and_production_empty_default() -> None:
    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            CORS_ORIGINS="https://app.steadyai.example",
        )
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        evil = await client.get("/api/health", headers={"Origin": "https://evil.test"})
        assert "access-control-allow-origin" not in evil.headers

        evil_opt = await client.options(
            "/api/health",
            headers={"Origin": "https://evil.test", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in evil_opt.headers

        ok = await client.get("/api/health", headers={"Origin": "https://app.steadyai.example"})
        assert ok.headers.get("access-control-allow-origin") == "https://app.steadyai.example"
        assert ok.headers.get("access-control-allow-credentials") == "true"

    prod_app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET="p" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            REDIS_URL="redis://localhost:6379/0",
            API_KEY_ENCRYPTION_KEY="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
            PUBLIC_BASE_URL="https://api.example.com",
        )
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=prod_app), base_url="http://testserver") as client:
        prod_blocked = await client.get("/api/health", headers={"Origin": "http://localhost:3001"})
        assert "access-control-allow-origin" not in prod_blocked.headers


@pytest.mark.asyncio
async def test_well_known_and_exercise_media(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_no_token = create_app(Settings(_env_file=None, APP_ENV="test"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_no_token), base_url="http://testserver") as client:
        r_missing = await client.get("/.well-known/openai-apps-challenge")
        assert r_missing.status_code == 404
        assert r_missing.json() == {"error": "Challenge token not configured"}

    app_with_token = create_app(
        Settings(_env_file=None, APP_ENV="test", OPENAI_APPS_CHALLENGE_TOKEN="challenge-abc")
    )
    media_dir = tmp_path / "exercise-media"
    media_dir.mkdir()
    (media_dir / "squat.gif").write_bytes(b"GIF89a")
    (media_dir / "plank.mp4").write_bytes(b"\x00\x00\x00\x18ftyp")
    monkeypatch.chdir(tmp_path)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_with_token),
        base_url="http://testserver",
    ) as client:
        r_ok = await client.get("/.well-known/openai-apps-challenge")
        assert r_ok.status_code == 200
        assert r_ok.text == "challenge-abc"
        assert r_ok.headers.get("content-type", "").startswith("text/plain")

        gif = await client.get("/media/exercises/squat.gif")
        assert gif.status_code == 200
        assert gif.headers.get("content-type") == "image/gif"

        mp4 = await client.get("/media/exercises/plank.mp4")
        assert mp4.status_code == 200
        assert mp4.headers.get("content-type") == "video/mp4"

        missing = await client.get("/media/exercises/unknown.gif")
        assert missing.status_code == 404
        assert missing.json() == {"error": "Exercise media not found"}


def test_camel_model_by_alias_serialization() -> None:
    class _Example(CamelModel):
        user_id: str
        workspace_id: str

    item = _Example(user_id="u1", workspace_id="w1")
    assert item.model_dump() == {"userId": "u1", "workspaceId": "w1"}
