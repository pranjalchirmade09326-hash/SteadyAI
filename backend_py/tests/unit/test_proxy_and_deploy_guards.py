from __future__ import annotations

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import Request, Response
from pydantic import ValidationError
from starlette.datastructures import Headers

from app import worker as worker_mod
from app.core.config import Settings
from app.core.rate_limit import create_limiter, get_client_ip, ip_rate_limit_key
from app.main import create_app
from app.mcp.oauth import (
    clear_oauth_cookie,
    get_oauth_authorize_url,
    get_oauth_protected_resource_url,
    get_oauth_token_url,
    set_oauth_cookie,
)
from app.services.notification_adapters import (
    ConsoleNotificationDispatcher,
    InAppNotificationDispatcher,
    NotificationJobData,
    build_default_dispatcher,
    is_real_notification_sender_configured,
)


def _make_request(
    *,
    peer_host: str,
    headers: list[tuple[str, str]] | None = None,
    settings: Settings,
) -> Request:
    app = type("FakeApp", (), {"state": type("FakeState", (), {"settings": settings})()})()
    raw_headers = Headers(raw=[(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or [])]).raw
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": raw_headers,
        "client": (peer_host, 54321),
        "app": app,
    }
    return Request(scope)


def test_trusted_proxy_ips_validation() -> None:
    with pytest.raises(ValidationError, match="wildcard"):
        Settings.model_validate({"APP_ENV": "development", "TRUSTED_PROXY_IPS": "*"})
    with pytest.raises(ValidationError, match="Invalid IP or CIDR"):
        Settings.model_validate({"APP_ENV": "development", "TRUSTED_PROXY_IPS": "not-an-ip"})

    cfg = Settings.model_validate({"APP_ENV": "development", "TRUSTED_PROXY_IPS": "127.0.0.1, 172.16.0.0/12"})
    assert cfg.trusted_proxy_ips == ["127.0.0.1", "172.16.0.0/12"]
    assert len(cfg.trusted_proxy_networks) == 2


def test_get_client_ip_ignores_spoofed_headers_and_walks_right_to_left() -> None:
    no_proxy = Settings.model_validate({"APP_ENV": "development", "TRUSTED_PROXY_IPS": ""})
    req_untrusted_default = _make_request(
        peer_host="198.51.100.7",
        headers=[("X-Forwarded-For", "203.0.113.1"), ("X-Real-IP", "203.0.113.2")],
        settings=no_proxy,
    )
    assert get_client_ip(req_untrusted_default) == "198.51.100.7"

    with_proxy = Settings.model_validate({"APP_ENV": "development", "TRUSTED_PROXY_IPS": "127.0.0.1,172.16.0.0/12"})
    # Untrusted peer cannot spoof headers even when TRUSTED_PROXY_IPS is set
    req_spoof = _make_request(
        peer_host="198.51.100.7",
        headers=[("X-Forwarded-For", "203.0.113.1"), ("X-Real-IP", "203.0.113.2")],
        settings=with_proxy,
    )
    assert get_client_ip(req_spoof) == "198.51.100.7"

    # Trusted proxy with attacker-prepended leftmost IP -> rightmost untrusted wins
    req_chained = _make_request(
        peer_host="172.18.0.5",
        headers=[("X-Forwarded-For", "1.2.3.4, 203.0.113.9, 172.18.0.2")],
        settings=with_proxy,
    )
    assert get_client_ip(req_chained) == "203.0.113.9"

    # Multiple X-Forwarded-For header lines joined in order
    req_multi = _make_request(
        peer_host="172.18.0.5",
        headers=[("X-Forwarded-For", "1.2.3.4"), ("X-Forwarded-For", "203.0.113.42")],
        settings=with_proxy,
    )
    assert get_client_ip(req_multi) == "203.0.113.42"

    # Malformed X-Forwarded-For ignored safely, falling back to valid X-Real-IP
    req_real_ip = _make_request(
        peer_host="127.0.0.1",
        headers=[("X-Forwarded-For", "garbage-value"), ("X-Real-IP", "203.0.113.77")],
        settings=with_proxy,
    )
    assert get_client_ip(req_real_ip) == "203.0.113.77"
    assert ip_rate_limit_key(req_real_ip) == "ip:203.0.113.77"

    # All-trusted chain falls back to leftmost trusted IP (or peer when no headers)
    req_internal = _make_request(
        peer_host="172.18.0.5",
        headers=[("X-Forwarded-For", "172.18.0.3, 172.18.0.2")],
        settings=with_proxy,
    )
    assert get_client_ip(req_internal) == "172.18.0.3"


@pytest.mark.asyncio
async def test_proxy_rate_limit_buckets_are_isolated_per_real_client() -> None:
    settings = Settings.model_validate(
        {
            "APP_ENV": "test",
            "TRUSTED_PROXY_IPS": "127.0.0.1",
        }
    )
    app = create_app(settings)
    lim = create_limiter(settings)
    app.state.limiter = lim

    @app.get("/_proxy-limited")
    @lim.limit("1/minute", key_func=ip_rate_limit_key)
    async def proxy_limited(request: Request) -> dict[str, str]:
        return {"ip": get_client_ip(request)}

    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        r_a1 = await client.get("/_proxy-limited", headers={"X-Forwarded-For": "203.0.113.10"})
        assert r_a1.status_code == 200 and r_a1.json() == {"ip": "203.0.113.10"}

        # Spoofing leftmost header must NOT evade bucket for 203.0.113.10
        r_a2 = await client.get("/_proxy-limited", headers={"X-Forwarded-For": "198.51.100.99, 203.0.113.10"})
        assert r_a2.status_code == 429

        # Distinct real client behind same proxy has its own bucket
        r_b1 = await client.get("/_proxy-limited", headers={"X-Forwarded-For": "203.0.113.20"})
        assert r_b1.status_code == 200 and r_b1.json() == {"ip": "203.0.113.20"}


def test_production_https_public_base_url_and_secure_cookies() -> None:
    fernet_key = Fernet.generate_key().decode("ascii")
    base_prod: dict[str, object] = {
        "APP_ENV": "production",
        "JWT_SECRET": "p" * 32,
        "DATABASE_URL": "postgresql://u:p@localhost:5432/db",
        "REDIS_URL": "redis://localhost:6379/0",
        "API_KEY_ENCRYPTION_KEY": fernet_key,
    }
    with pytest.raises(ValidationError, match="PUBLIC_BASE_URL must use https://"):
        Settings.model_validate({**base_prod, "PUBLIC_BASE_URL": "http://api.example.com"})

    with pytest.raises(ValidationError, match="Supabase OAuth"):
        Settings.model_validate(
            {
                **base_prod,
                "SUPABASE_URL": "https://proj.supabase.co",
                "SUPABASE_PUBLISHABLE_KEY": "pub-key",
            }
        )

    prod_https = Settings.model_validate(
        {
            **base_prod,
            "PUBLIC_BASE_URL": "https://api.example.com/",
            "SUPABASE_URL": "https://proj.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "pub-key",
        }
    )
    assert get_oauth_authorize_url(prod_https) == "https://api.example.com/oauth/authorize"
    assert get_oauth_token_url(prod_https) == "https://api.example.com/oauth/token"
    assert get_oauth_protected_resource_url(prod_https) == "https://api.example.com/.well-known/oauth-protected-resource"

    resp = Response()
    set_oauth_cookie(resp, "steadyai_oauth_csrf", "tok", settings=prod_https, max_age_seconds=60)
    clear_oauth_cookie(resp, "steadyai_mcp_session", settings=prod_https)
    set_cookies = resp.headers.getlist("set-cookie")
    assert len(set_cookies) == 2
    assert all("Secure" in hdr and "HttpOnly" in hdr and "SameSite=lax" in hdr for hdr in set_cookies)


def test_apps_mcp_api_key_min_length_and_optional() -> None:
    unset = Settings.model_validate({"APP_ENV": "development", "APPS_MCP_API_KEY": ""})
    assert unset.apps_mcp_api_key == ""

    with pytest.raises(ValidationError, match="APPS_MCP_API_KEY must be at least 32"):
        Settings.model_validate({"APP_ENV": "development", "APPS_MCP_API_KEY": "too-short-key"})

    valid = Settings.model_validate({"APP_ENV": "development", "APPS_MCP_API_KEY": "k" * 32})
    assert len(valid.apps_mcp_api_key) == 32


@pytest.mark.asyncio
async def test_production_notifications_never_mark_sent_and_worker_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fernet_key = Fernet.generate_key().decode("ascii")
    prod_settings = Settings.model_validate(
        {
            "APP_ENV": "production",
            "JWT_SECRET": "p" * 32,
            "DATABASE_URL": "postgresql://u:p@localhost:5432/db",
            "REDIS_URL": "redis://localhost:6379/0",
            "API_KEY_ENCRYPTION_KEY": fernet_key,
            "NOTIFICATION_DISPATCHER": "console",
        }
    )
    assert is_real_notification_sender_configured(prod_settings) is False

    job = NotificationJobData(
        job_id="DAILY_CHECK_IN_REMINDER:u1:20261225090000",
        user_id="u1",
        type="DAILY_CHECK_IN_REMINDER",
        scheduled_at_utc="2026-12-25T09:00:00.000Z",
        timezone="UTC",
        payload={},
    )
    console_res = await ConsoleNotificationDispatcher(app_env="production").dispatch(job)
    assert console_res.delivered is False
    assert "No real notification sender" in console_res.message

    in_app_res = await InAppNotificationDispatcher(app_env="production").dispatch(job)
    assert in_app_res.delivered is False
    assert "No real notification sender" in in_app_res.message

    default_disp = build_default_dispatcher(prod_settings)
    assert (await default_disp.dispatch(job)).delivered is False

    none_dev_settings = Settings.model_validate(
        {
            "APP_ENV": "development",
            "NOTIFICATION_DISPATCHER": "none",
        }
    )
    none_disp = build_default_dispatcher(none_dev_settings)
    none_res = await none_disp.dispatch(job)
    assert none_res.delivered is False
    assert "disabled" in none_res.message.lower()

    with pytest.raises(worker_mod.WorkerConfigError, match="Refusing to start reminder worker in production"):
        await worker_mod.run_worker_loop(once=True, settings=prod_settings)


def test_worker_main_refuses_production_without_real_sender(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fernet_key = Fernet.generate_key().decode("ascii")
    prod_settings = Settings.model_validate(
        {
            "APP_ENV": "production",
            "JWT_SECRET": "p" * 32,
            "DATABASE_URL": "postgresql://u:p@localhost:5432/db",
            "REDIS_URL": "redis://localhost:6379/0",
            "API_KEY_ENCRYPTION_KEY": fernet_key,
            "NOTIFICATION_DISPATCHER": "console",
        }
    )
    monkeypatch.setattr(worker_mod, "get_settings", lambda: prod_settings)
    assert worker_mod.main(["--once"]) == 1
    assert "Refusing to start reminder worker in production" in caplog.text
