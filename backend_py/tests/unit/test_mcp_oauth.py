from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import Settings
from app.mcp.oauth import (
    build_authorize_return_to,
    is_allowed_redirect_uri,
    is_valid_return_to,
    render_oauth_login_page,
    sha256_base64url,
    validate_authorize_query,
    verify_pkce_s256,
)
from app.mcp.oauth_store import (
    InMemoryOAuthStateStore,
    McpAuthorizationCode,
    McpOAuthSession,
    PendingSupabaseFlow,
    RedisOAuthStateStore,
    build_oauth_store,
)
from app.mcp.tools import TOOLS, WIDGET_DESCRIPTION_BY_URI, WIDGET_HTML_BY_URI, WIDGET_RESOURCES


class _FakeAsyncRedis:
    """Minimal in-memory fake mirroring redis.asyncio SET/GET/GETDEL/DELETE semantics."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.closed = False

    async def set(self, key: str, value: str, *, ex: int | None = None) -> bool:
        self.kv[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def getdel(self, key: str) -> str | None:
        return self.kv.pop(key, None)

    async def delete(self, key: str) -> int:
        return 1 if self.kv.pop(key, None) is not None else 0

    async def aclose(self) -> None:
        self.closed = True


def _oauth_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "APP_ENV": "test",
        "PUBLIC_BASE_URL": "https://api.steadyai.test",
        "SUPABASE_URL": "https://stub.supabase.invalid",
        "SUPABASE_PUBLISHABLE_KEY": "stub-publishable-key",
        "OAUTH_ALLOWED_REDIRECT_URIS": "https://chatgpt.com/connector_platform_oauth_redirect,http://127.0.0.1:8080/cb",
    }
    base.update(overrides)
    return Settings(**base)


def test_production_config_requires_valid_redis_and_forbids_in_memory_store() -> None:
    fernet_key = Fernet.generate_key().decode("ascii")
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(
            APP_ENV="production",
            JWT_SECRET="s" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            API_KEY_ENCRYPTION_KEY=fernet_key,
            REDIS_URL="",
        )
    with pytest.raises(ValidationError, match="redis://"):
        Settings(
            APP_ENV="production",
            JWT_SECRET="s" * 32,
            DATABASE_URL="postgresql://u:p@localhost:5432/db",
            API_KEY_ENCRYPTION_KEY=fernet_key,
            REDIS_URL="http://localhost:6379/0",
        )
    prod_settings = Settings(
        APP_ENV="production",
        JWT_SECRET="s" * 32,
        DATABASE_URL="postgresql://u:p@localhost:5432/db",
        API_KEY_ENCRYPTION_KEY=fernet_key,
        REDIS_URL="redis://localhost:6379/0",
        PUBLIC_BASE_URL="https://api.steadyai.test",
    )
    store = build_oauth_store(prod_settings)
    assert isinstance(store, RedisOAuthStateStore)

    with pytest.raises(RuntimeError, match="production"):
        InMemoryOAuthStateStore(app_env="production")

    bypass_settings = prod_settings.model_copy(update={"redis_url": ""})
    with pytest.raises(RuntimeError, match="REDIS_URL"):
        build_oauth_store(bypass_settings)


@pytest.mark.asyncio
async def test_redis_oauth_store_atomic_single_use_and_ttls() -> None:
    fake = _FakeAsyncRedis()
    store = RedisOAuthStateStore("redis://unused:6379/0", client=fake)  # type: ignore[arg-type]
    now_ms = int(time.time() * 1000)

    flow = PendingSupabaseFlow("f1", "google", "https://api.steadyai.test/oauth/authorize?x=1", "v1", now_ms, now_ms + 60_000)
    await store.save_flow(flow, 600)
    assert fake.ttls["steadyai:oauth:flow:f1"] == 600
    assert (await store.consume_flow("f1")) == flow
    assert (await store.consume_flow("f1")) is None

    sess = McpOAuthSession("s1", "tok", "ref", "uid-1", "u@test.local", now_ms, now_ms + 60_000)
    await store.save_session(sess, 3600)
    assert fake.ttls["steadyai:oauth:session:s1"] == 3600
    assert (await store.get_session("s1")) == sess
    await store.delete_session("s1")
    assert (await store.get_session("s1")) is None

    code = McpAuthorizationCode("c1", "s1", "client-1", "https://chatgpt.com/connector_platform_oauth_redirect", "openid", "ch", "S256", now_ms, now_ms + 30_000)
    await store.save_code(code, 300)
    assert fake.ttls["steadyai:oauth:code:c1"] == 300
    results = await asyncio.gather(*(store.consume_code("c1") for _ in range(5)))
    assert sum(1 for r in results if r is not None) == 1
    await store.close()
    assert fake.closed is True


def test_redirect_uri_allowlist_and_return_to_guards() -> None:
    settings = _oauth_settings()
    assert is_allowed_redirect_uri("https://chatgpt.com/connector_platform_oauth_redirect", settings) is True
    assert is_allowed_redirect_uri("http://127.0.0.1:8080/cb", settings) is True

    for hostile in (
        "",
        "https://evil.example/cb",
        "https://chatgpt.com/connector_platform_oauth_redirect/",
        "https://chatgpt.com/connector_platform_oauth_redirect?extra=1",
        "https://chatgpt.com/connector_platform_oauth_redirect#frag",
        "https://user:pass@chatgpt.com/connector_platform_oauth_redirect",
        "http://evil.example/cb",
        "javascript:alert(1)",
        "http://127.0.0.1:9999/cb",
    ):
        assert is_allowed_redirect_uri(hostile, settings) is False, f"Should reject {hostile!r}"

    # Empty allowlist fails closed
    empty_settings = _oauth_settings(OAUTH_ALLOWED_REDIRECT_URIS="")
    assert is_allowed_redirect_uri("https://chatgpt.com/connector_platform_oauth_redirect", empty_settings) is False

    good_return = build_authorize_return_to(
        [
            ("response_type", "code"),
            ("client_id", "client-1"),
            ("redirect_uri", "https://chatgpt.com/connector_platform_oauth_redirect"),
            ("state", "st"),
            ("code_challenge", "ch"),
            ("code_challenge_method", "S256"),
        ],
        settings,
    )
    assert is_valid_return_to(good_return, settings) is True

    for bad_return in (
        "",
        "https://api.steadyai.test/oauth/authorize.evil.com/cb?redirect_uri=https://chatgpt.com/connector_platform_oauth_redirect",
        "https://api.steadyai.test@evil.com/oauth/authorize?redirect_uri=https://chatgpt.com/connector_platform_oauth_redirect",
        "https://api.steadyai.test/oauth/authorize?redirect_uri=https://evil.example/cb",
        "https://api.steadyai.test/oauth/authorize",
        "https://api.steadyai.test/other?redirect_uri=https://chatgpt.com/connector_platform_oauth_redirect",
        f"{good_return}#frag",
    ):
        assert is_valid_return_to(bad_return, settings) is False, f"Should reject return_to {bad_return!r}"


def test_pkce_s256_and_authorize_query_validation() -> None:
    verifier = "a" * 43
    challenge = sha256_base64url(verifier)
    assert verify_pkce_s256(verifier, challenge) is True
    assert verify_pkce_s256("b" * 43, challenge) is False
    assert verify_pkce_s256("", challenge) is False
    assert verify_pkce_s256(verifier, "") is False

    settings = _oauth_settings()
    cid, ruri, state, scope, ch = validate_authorize_query(
        {
            "response_type": "code",
            "client_id": "cli-1",
            "redirect_uri": "https://chatgpt.com/connector_platform_oauth_redirect",
            "state": "xyz",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        settings,
    )
    assert (cid, ruri, state, scope, ch) == (
        "cli-1",
        "https://chatgpt.com/connector_platform_oauth_redirect",
        "xyz",
        "openid profile email",
        challenge,
    )
    with pytest.raises(ValueError, match="S256"):
        validate_authorize_query(
            {
                "response_type": "code",
                "client_id": "cli-1",
                "redirect_uri": "https://chatgpt.com/connector_platform_oauth_redirect",
                "state": "xyz",
                "code_challenge": challenge,
                "code_challenge_method": "plain",
            },
            settings,
        )


def test_login_page_html_escapes_all_reflected_inputs_and_widget_catalog_complete() -> None:
    html_out = render_oauth_login_page(
        authorize_url='https://api.steadyai.test/oauth/authorize?state="></script><script>alert(1)</script>',
        csrf_token='tok" onload="alert(2)',
        error="<script>alert(3)</script><img src=x onerror=alert(4)>",
    )
    assert "<script>alert(1)</script>" not in html_out
    assert "<script>alert(3)</script>" not in html_out
    assert "<img src=x onerror=alert(4)>" not in html_out
    assert 'onload="alert(2)' not in html_out
    assert "&lt;script&gt;alert(3)&lt;/script&gt;" in html_out
    assert "data-return-to=" in html_out
    assert "data-csrf-token=" in html_out

    assert len(TOOLS) == 11
    assert len(WIDGET_RESOURCES) == 5
    for res in WIDGET_RESOURCES:
        uri = str(res["uri"])
        assert WIDGET_HTML_BY_URI.get(uri, "").startswith("<!doctype html>")
        assert WIDGET_DESCRIPTION_BY_URI.get(uri)


@pytest.mark.asyncio
async def test_sign_in_supabase_with_password_sanitizes_upstream_errors() -> None:
    import httpx

    from app.mcp.oauth import SupabaseAuthError, sign_in_supabase_with_password

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "msg": "User account locked in internal tenant shard-7",
                "error_description": "Upstream internal failure detail",
            },
        )

    transport = httpx.MockTransport(_handler)
    settings = _oauth_settings()
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(SupabaseAuthError) as exc_info:
            await sign_in_supabase_with_password(client, settings, "user@example.test", "wrong-pass")
    assert str(exc_info.value) == "Invalid email or password"
    assert "shard-7" not in str(exc_info.value)
    assert "Upstream internal" not in str(exc_info.value)
