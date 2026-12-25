from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import redis.asyncio as aioredis
from cryptography.fernet import Fernet
from fastapi import FastAPI

from app.core.config import Settings
from app.core.db import get_db
from app.core.rate_limit import limiter
from app.main import create_app
from app.mcp.oauth_store import (
    CODE_KEY_PREFIX,
    FLOW_KEY_PREFIX,
    SESSION_KEY_PREFIX,
    McpAuthorizationCode,
    McpOAuthSession,
    PendingSupabaseFlow,
    RedisOAuthStateStore,
)


def _require_redis_url() -> str:
    url = os.environ.get("TEST_REDIS_URL", "").strip()
    if not url:
        pytest.fail("TEST_REDIS_URL must be set to run live Redis integration tests")
    return url


@pytest.mark.asyncio
async def test_redis_oauth_store_live_getdel_concurrency_and_ttls() -> None:
    redis_url = _require_redis_url()
    tag = uuid.uuid4().hex[:12]
    flow_id = f"ci-flow-{tag}"
    sess_id = f"ci-sess-{tag}"
    code_id = f"ci-code-{tag}"
    raw_client = aioredis.from_url(redis_url, decode_responses=True)
    store = RedisOAuthStateStore(redis_url, client=raw_client)
    now_ms = int(time.time() * 1000)

    try:
        # Flow save + TTL + single-use GETDEL
        flow = PendingSupabaseFlow(
            id=flow_id,
            provider="google",
            return_to="https://api.example.com/oauth/authorize?state=ok",
            code_verifier="verifier-live",
            created_at=now_ms,
            expires_at=now_ms + 60_000,
        )
        await store.save_flow(flow, 120)
        flow_ttl = await raw_client.ttl(f"{FLOW_KEY_PREFIX}{flow_id}")
        assert 1 <= flow_ttl <= 120
        assert (await store.consume_flow(flow_id)) == flow
        assert (await store.consume_flow(flow_id)) is None

        # Session save + get + TTL + delete
        sess = McpOAuthSession(
            id=sess_id,
            access_token="tok-live",
            refresh_token="ref-live",
            user_id=str(uuid.uuid4()),
            user_email="ci@example.test",
            created_at=now_ms,
            expires_at=now_ms + 60_000,
        )
        await store.save_session(sess, 120)
        sess_ttl = await raw_client.ttl(f"{SESSION_KEY_PREFIX}{sess_id}")
        assert 1 <= sess_ttl <= 120
        assert (await store.get_session(sess_id)) == sess
        await store.delete_session(sess_id)
        assert (await store.get_session(sess_id)) is None

        # Authorization code atomic GETDEL under 10 concurrent consumers
        auth_code = McpAuthorizationCode(
            code=code_id,
            session_id=sess_id,
            client_id="ci-client",
            redirect_uri="https://chatgpt.com/connector_platform_oauth_redirect",
            scope="openid profile email",
            code_challenge="challenge-live",
            code_challenge_method="S256",
            created_at=now_ms,
            expires_at=now_ms + 60_000,
        )
        await store.save_code(auth_code, 120)
        code_ttl = await raw_client.ttl(f"{CODE_KEY_PREFIX}{code_id}")
        assert 1 <= code_ttl <= 120

        winners = await asyncio.gather(*(store.consume_code(code_id) for _ in range(10)))
        non_null = [item for item in winners if item is not None]
        assert len(non_null) == 1
        assert non_null[0] == auth_code
        assert (await store.consume_code(code_id)) is None
    finally:
        await raw_client.delete(
            f"{FLOW_KEY_PREFIX}{flow_id}",
            f"{SESSION_KEY_PREFIX}{sess_id}",
            f"{CODE_KEY_PREFIX}{code_id}",
        )
        await store.close()


@pytest.mark.asyncio
async def test_slowapi_redis_shared_across_app_instances() -> None:
    redis_url = _require_redis_url()
    # Use a deterministic TEST-NET-2 IP unique per test run for clean Redis isolation.
    last_octet = (int(uuid.uuid4().hex[:2], 16) % 200) + 10
    client_ip = f"198.51.100.{last_octet}"
    raw_client = aioredis.from_url(redis_url, decode_responses=True)
    fernet_key = Fernet.generate_key().decode("ascii")

    # APP_ENV="development" with REDIS_URL resolves slowapi storage to Redis (unlike APP_ENV="test").
    def _build_worker_app() -> FastAPI:
        cfg = Settings(
            _env_file=None,
            APP_ENV="development",
            DATABASE_URL="postgresql://postgres:postgres@127.0.0.1:5432/unused",
            REDIS_URL=redis_url,
            JWT_SECRET="ci-redis-rate-limit-secret-0123456789abcdef",
            API_KEY_ENCRYPTION_KEY=fernet_key,
            ALLOW_DEV_AUTH=False,
        )
        app = create_app(cfg)

        async def _fake_db() -> AsyncIterator[None]:
            yield None

        # /api/auth/login validates empty JSON and triggers @limiter before touching DB.
        app.dependency_overrides[get_db] = _fake_db
        return app

    try:
        # limits.storage.RedisStorage prefixes keys with "LIMITS:" (e.g. LIMITS:LIMITER/ip:<ip>/...).
        key_pattern = f"LIMITS:LIMITER/ip:{client_ip}/*"
        # Remove any stale keys for this IP from a prior interrupted run.
        stale_keys = await raw_client.keys(key_pattern)
        if stale_keys:
            await raw_client.delete(*stale_keys)

        worker_a = _build_worker_app()
        assert limiter._storage_uri == redis_url  # type: ignore[attr-defined]

        transport_a = httpx.ASGITransport(app=worker_a, client=(client_ip, 50000))
        async with httpx.AsyncClient(transport=transport_a, base_url="http://testserver") as client_a:
            for idx in range(6):
                resp = await client_a.post("/api/auth/login", json={})
                assert resp.status_code == 400, f"worker A request {idx + 1}: {resp.text}"

        redis_keys = await raw_client.keys(key_pattern)
        assert len(redis_keys) >= 1, "Expected slowapi rate-limit counter key to be persisted in Redis"

        # Simulate a second worker sharing the same Redis-backed limiter state.
        worker_b = _build_worker_app()
        assert limiter._storage_uri == redis_url  # type: ignore[attr-defined]
        transport_b = httpx.ASGITransport(app=worker_b, client=(client_ip, 50001))
        async with httpx.AsyncClient(transport=transport_b, base_url="http://testserver") as client_b:
            for idx in range(4):
                resp = await client_b.post("/api/auth/login", json={})
                assert resp.status_code == 400, f"worker B request {idx + 1}: {resp.text}"
            blocked = await client_b.post("/api/auth/login", json={})
            assert blocked.status_code == 429
            assert blocked.json() == {"error": "Rate limit exceeded"}
    finally:
        cleanup_keys = await raw_client.keys(f"LIMITS:LIMITER/ip:{client_ip}/*")
        if cleanup_keys:
            await raw_client.delete(*cleanup_keys)
        await raw_client.aclose()
        # Restore in-memory limiter for any subsequent test in the same process.
        from app.core.rate_limit import configure_rate_limiter

        test_cfg = Settings(_env_file=None, APP_ENV="test")
        configure_rate_limiter(create_app(test_cfg), test_cfg)
