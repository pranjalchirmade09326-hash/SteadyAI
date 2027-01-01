from __future__ import annotations

import httpx
import pytest
from fastapi import Request

from app.core.config import Settings
from app.core.rate_limit import create_limiter, rate_limit_key, resolve_rate_limit_storage_uri
from app.core.security import sign_jwt
from app.main import create_app


def test_storage_uri_resolution() -> None:
    test_cfg = Settings(_env_file=None, APP_ENV="test", REDIS_URL="redis://redis:6379/0")
    assert resolve_rate_limit_storage_uri(test_cfg) == "memory://"

    dev_no_redis = Settings(_env_file=None, APP_ENV="development", REDIS_URL="")
    assert resolve_rate_limit_storage_uri(dev_no_redis) == "memory://"

    dev_with_redis = Settings(_env_file=None, APP_ENV="development", REDIS_URL="redis://localhost:6379/1")
    assert resolve_rate_limit_storage_uri(dev_with_redis) == "redis://localhost:6379/1"

    prod_cfg = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET="p" * 32,
        DATABASE_URL="postgresql://u:p@localhost:5432/db",
        REDIS_URL="redis://redis:6379/0",
        API_KEY_ENCRYPTION_KEY="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        PUBLIC_BASE_URL="https://api.example.com",
    )
    assert resolve_rate_limit_storage_uri(prod_cfg) == "redis://redis:6379/0"


@pytest.mark.asyncio
async def test_rate_limit_21st_request_returns_429_and_is_per_user() -> None:
    secret = "rate-limit-test-secret-012345678901"
    settings = Settings(_env_file=None, APP_ENV="test", JWT_SECRET=secret)
    app = create_app(settings)
    demo_limiter = create_limiter(settings)
    app.state.limiter = demo_limiter

    @app.get("/_test-limited")
    @demo_limiter.limit("20/minute")
    async def limited_demo(request: Request) -> dict[str, str]:
        return {"key": rate_limit_key(request)}

    token_user_a = sign_jwt("user-a", secret=secret)
    token_user_b = sign_jwt("user-b", secret=secret)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        for idx in range(20):
            resp = await client.get("/_test-limited", headers={"Authorization": f"Bearer {token_user_a}"})
            assert resp.status_code == 200, f"request {idx + 1} for user-a failed"
            assert resp.json() == {"key": "user:user-a"}

        blocked = await client.get("/_test-limited", headers={"Authorization": f"Bearer {token_user_a}"})
        assert blocked.status_code == 429
        assert blocked.json() == {"error": "Rate limit exceeded"}

        # Different verified user has an independent bucket
        other_user = await client.get("/_test-limited", headers={"Authorization": f"Bearer {token_user_b}"})
        assert other_user.status_code == 200
        assert other_user.json() == {"key": "user:user-b"}

        # Invalid JWT falls back to client IP bucket
        bad_tok = await client.get("/_test-limited", headers={"Authorization": "Bearer not-a-jwt"})
        assert bad_tok.status_code == 200
        assert bad_tok.json()["key"].startswith("ip:")


def test_configure_rate_limiter_rebinds_shared_route_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.rate_limit import configure_rate_limiter, limiter

    captured_uris: list[str] = []

    class _FakeStorage:
        pass

    class _FakeStrategy:
        def __init__(self, _storage: object) -> None:
            pass

    def _fake_storage_from_string(uri: str, **_kwargs: object) -> _FakeStorage:
        captured_uris.append(uri)
        return _FakeStorage()

    monkeypatch.setattr("app.core.rate_limit.storage_from_string", _fake_storage_from_string)
    monkeypatch.setitem(__import__("app.core.rate_limit", fromlist=["STRATEGIES"]).STRATEGIES, "fixed-window", _FakeStrategy)

    original_uri = limiter._storage_uri  # type: ignore[attr-defined]
    original_storage = limiter._storage  # type: ignore[attr-defined]
    original_engine = limiter._limiter  # type: ignore[attr-defined]
    try:
        dev_cfg = Settings(_env_file=None, APP_ENV="development", REDIS_URL="redis://fake-redis:6379/2")
        app = create_app(dev_cfg)
        returned = configure_rate_limiter(app, dev_cfg)
        assert returned is limiter
        assert app.state.limiter is limiter
        assert limiter._storage_uri == "redis://fake-redis:6379/2"  # type: ignore[attr-defined]
        assert captured_uris == ["redis://fake-redis:6379/2"]
    finally:
        limiter._storage_uri = original_uri  # type: ignore[attr-defined]
        limiter._storage = original_storage  # type: ignore[attr-defined]
        limiter._limiter = original_engine  # type: ignore[attr-defined]
        limiter._storage_dead = False  # type: ignore[attr-defined]
