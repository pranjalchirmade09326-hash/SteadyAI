from __future__ import annotations

import asyncio
import datetime as dt
import os
import re
import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from sqlalchemy import delete, select

from app.core.config import LlmProvider, Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.rate_limit import limiter
from app.mcp.oauth import (
    MCP_SESSION_COOKIE,
    OAUTH_CSRF_COOKIE,
    SUPABASE_FLOW_COOKIE,
    sha256_base64url,
)
from app.mcp.oauth_store import McpAuthorizationCode, OAuthStateStore
from app.models.challenge import Challenge, ChallengeParticipation, CommunityGroup
from app.models.community import Post
from app.models.enums import ChallengeStatus, ParticipationStatus, UserRole
from app.models.health import HealthRecord
from app.models.nutrition import NutritionEntry
from app.models.user import User, Workspace

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
PUBLIC_BASE = "https://api.steadyai.test"
ALLOWED_REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
SUPA_URL = "https://stub.supabase.invalid"
SUPA_KEY = "stub-publishable-key"
SERVICE_KEY = "mcp-test-service-key-0123456789abcdef"


def _make_settings(*, llm_provider: LlmProvider = "fake") -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=TEST_DB_URL,
        JWT_SECRET="phase8-mcp-oauth-jwt-secret-0123456789abcdef",
        ALLOW_DEV_AUTH=False,
        PUBLIC_BASE_URL=PUBLIC_BASE,
        SUPABASE_URL=SUPA_URL,
        SUPABASE_PUBLISHABLE_KEY=SUPA_KEY,
        APPS_MCP_API_KEY=SERVICE_KEY,
        OAUTH_ALLOWED_REDIRECT_URIS=[ALLOWED_REDIRECT],
        LLM_PROVIDER=llm_provider,
    )


def _extract_csrf(html_text: str) -> str:
    m = re.search(r'data-csrf-token="([^"]+)"', html_text)
    assert m is not None, "Missing data-csrf-token attribute on login form"
    return m.group(1)


@pytest.mark.asyncio
async def test_oauth_pkce_flows_csrf_security_concurrency_and_deactivated_users(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", "phase8-mcp-oauth-jwt-secret-0123456789abcdef")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()
    limiter.reset()

    from app.main import create_app

    app = create_app(_make_settings())
    store: OAuthStateStore = app.state.oauth_store

    tag = uuid.uuid4().hex[:8]
    uid_active = uuid.UUID(f"81000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_deact = uuid.UUID(f"81000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    ws1 = f"ws-p8-a-{tag}"
    ws2 = f"ws-p8-d-{tag}"

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=uid_active, email=f"a_{tag}@test.local", username=f"a_{tag}", role=UserRole.MEMBER),
                    User(
                        id=uid_deact,
                        email=f"d_{tag}@test.local",
                        username=f"d_{tag}",
                        role=UserRole.MEMBER,
                        deactivated_at=dt.datetime(2026, 3, 1, 0, 0),
                    ),
                    Workspace(id=ws1, name="W1", owner_id=uid_active),
                    Workspace(id=ws2, name="W2", owner_id=uid_deact),
                ]
            )
            await session.commit()

        verifier = "v" * 48
        challenge = sha256_base64url(verifier)
        auth_params = {
            "response_type": "code",
            "client_id": "chatgpt-client",
            "redirect_uri": ALLOWED_REDIRECT,
            "state": "state-123",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }

        with respx.mock(assert_all_mocked=True) as mock_http:
            mock_http.post(f"{SUPA_URL}/auth/v1/token", params={"grant_type": "password"}).mock(
                side_effect=lambda req: httpx.Response(
                    200,
                    json={
                        "access_token": (
                            "supa-deact-tok"
                            if b"deact@" in req.content
                            else "supa-active-tok"
                        ),
                        "refresh_token": (
                            "supa-deact-ref"
                            if b"deact@" in req.content
                            else "supa-active-ref"
                        ),
                        "expires_in": 3600,
                        "user": {
                            "id": str(uid_deact if b"deact@" in req.content else uid_active),
                            "email": f"d_{tag}@test.local" if b"deact@" in req.content else f"a_{tag}@test.local",
                        },
                    },
                )
            )
            mock_http.post(f"{SUPA_URL}/auth/v1/token", params={"grant_type": "pkce"}).mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "access_token": "supa-pkce-tok",
                        "refresh_token": "supa-pkce-ref",
                        "expires_in": 3600,
                        "user": {"id": str(uid_active), "email": f"a_{tag}@test.local"},
                    },
                )
            )
            mock_http.post(f"{SUPA_URL}/auth/v1/token", params={"grant_type": "refresh_token"}).mock(
                side_effect=lambda req: httpx.Response(
                    200,
                    json={
                        "access_token": (
                            "supa-deact-refreshed"
                            if b"deact-ref" in req.content
                            else "supa-active-refreshed"
                        ),
                        "refresh_token": "supa-new-ref",
                        "expires_in": 1800,
                    },
                )
            )
            mock_http.get(f"{SUPA_URL}/auth/v1/user").mock(
                side_effect=lambda req: httpx.Response(
                    200,
                    json={
                        "id": (
                            str(uid_deact)
                            if "deact" in req.headers.get("authorization", "")
                            else str(uid_active)
                        ),
                        "email": f"a_{tag}@test.local",
                    },
                )
            )

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=PUBLIC_BASE,
                follow_redirects=False,
            ) as client:
                # 1. Discovery metadata with PUBLIC_BASE_URL set
                r_pr = await client.get("/.well-known/oauth-protected-resource")
                assert r_pr.status_code == 200
                assert r_pr.json()["resource"] == f"{PUBLIC_BASE}/mcp"
                assert r_pr.json()["authorization_servers"] == [PUBLIC_BASE]

                r_as = await client.get("/.well-known/oauth-authorization-server")
                assert r_as.status_code == 200
                assert r_as.json()["authorization_endpoint"] == f"{PUBLIC_BASE}/oauth/authorize"
                assert r_as.json()["token_endpoint"] == f"{PUBLIC_BASE}/oauth/token"

                r_oidc = await client.get("/.well-known/openid-configuration")
                assert r_oidc.status_code == 200
                assert r_oidc.json()["jwks_uri"] == f"{PUBLIC_BASE}/.well-known/jwks.json"

                # 2. Hostile redirect_uri & reflected XSS in EVERY authorize query param
                r_evil = await client.get(
                    "/oauth/authorize",
                    params={**auth_params, "redirect_uri": "https://evil.example/cb"},
                )
                assert r_evil.status_code == 400
                assert "redirect_uri is not allowed" in r_evil.text

                script_payload = "<script>alert(1)</script>"
                for param in (
                    "response_type",
                    "client_id",
                    "redirect_uri",
                    "state",
                    "scope",
                    "code_challenge",
                    "code_challenge_method",
                ):
                    r_xss = await client.get(
                        "/oauth/authorize",
                        params={**auth_params, param: script_payload},
                    )
                    assert script_payload not in r_xss.text, f"Unescaped script in {param}"

                # 3. Login page sets CSRF cookie (HttpOnly, SameSite=Lax, Secure for https issuer)
                r_login_page = await client.get("/oauth/authorize", params=auth_params)
                assert r_login_page.status_code == 200
                csrf = _extract_csrf(r_login_page.text)
                set_cookie_hdr = r_login_page.headers.get("set-cookie", "")
                assert OAUTH_CSRF_COOKIE in set_cookie_hdr
                assert "HttpOnly" in set_cookie_hdr
                assert "Secure" in set_cookie_hdr

                # 4. return_to prefix bypass rejected on both /oauth/login and /oauth/login/password
                bypass_return = f"{PUBLIC_BASE}/oauth/authorize.evil.com/x?redirect_uri={ALLOWED_REDIRECT}"
                assert (
                    await client.get("/oauth/login", params={"provider": "google", "return_to": bypass_return})
                ).status_code == 400
                assert (
                    await client.post(
                        "/oauth/login/password",
                        headers={"X-CSRF-Token": csrf},
                        json={"email": "a@b.c", "password": "pw", "return_to": bypass_return},
                    )
                ).status_code == 400

                # 5. CSRF mismatch / missing rejected (403)
                return_to_url = f"{PUBLIC_BASE}/oauth/authorize?" + "&".join(f"{k}={v}" for k, v in auth_params.items())
                r_no_csrf = await client.post(
                    "/oauth/login/password",
                    headers={"X-CSRF-Token": "wrong-csrf"},
                    json={"email": f"a_{tag}@test.local", "password": "pw", "return_to": return_to_url},
                )
                assert r_no_csrf.status_code == 403

                # 6. Deactivated user rejected at password login (401)
                r_deact_pw = await client.post(
                    "/oauth/login/password",
                    headers={"X-CSRF-Token": csrf},
                    json={"email": "deact@test.local", "password": "pw", "return_to": return_to_url},
                )
                assert r_deact_pw.status_code == 401

                # 7. Active user password login succeeds -> authorize issues code -> form-encoded /oauth/token
                r_pw_ok = await client.post(
                    "/oauth/login/password",
                    headers={"X-CSRF-Token": csrf},
                    json={"email": f"a_{tag}@test.local", "password": "pw", "return_to": return_to_url},
                )
                assert r_pw_ok.status_code == 200
                assert MCP_SESSION_COOKIE in r_pw_ok.headers.get("set-cookie", "")

                r_code = await client.get("/oauth/authorize", params=auth_params)
                assert r_code.status_code == 302
                loc = urlsplit(r_code.headers["location"])
                assert f"{loc.scheme}://{loc.netloc}{loc.path}" == ALLOWED_REDIRECT
                qs = parse_qs(loc.query)
                assert qs["state"] == ["state-123"]
                code1 = qs["code"][0]

                # Concurrent redemption of code1 (x5) -> EXACTLY ONE 200, FOUR 400!
                race_resps = await asyncio.gather(
                    *(
                        client.post(
                            "/oauth/token",
                            data={
                                "grant_type": "authorization_code",
                                "code": code1,
                                "redirect_uri": ALLOWED_REDIRECT,
                                "client_id": "chatgpt-client",
                                "code_verifier": verifier,
                            },
                        )
                        for _ in range(5)
                    )
                )
                codes = [r.status_code for r in race_resps]
                assert codes.count(200) == 1, f"Expected exactly one 200, got {codes}"
                assert codes.count(400) == 4, f"Expected four 400s, got {codes}"
                win = next(r for r in race_resps if r.status_code == 200)
                assert win.headers.get("cache-control") == "no-store"
                assert win.json()["access_token"] == "supa-active-tok"

                # Replayed code1 fails cleanly
                r_replay = await client.post(
                    "/oauth/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code1,
                        "redirect_uri": ALLOWED_REDIRECT,
                        "client_id": "chatgpt-client",
                        "code_verifier": verifier,
                    },
                )
                assert r_replay.status_code == 400

                # 8. Negative token tests: wrong verifier, wrong redirect_uri, wrong client_id, expired code
                async def _issue_code() -> str:
                    r = await client.get("/oauth/authorize", params=auth_params)
                    assert r.status_code == 302
                    return parse_qs(urlsplit(r.headers["location"]).query)["code"][0]

                c_bad_v = await _issue_code()
                assert (
                    await client.post(
                        "/oauth/token",
                        json={
                            "grant_type": "authorization_code",
                            "code": c_bad_v,
                            "redirect_uri": ALLOWED_REDIRECT,
                            "client_id": "chatgpt-client",
                            "code_verifier": "wrong" * 10,
                        },
                    )
                ).status_code == 400
                # Single-use burned even after bad verifier
                assert (
                    await client.post(
                        "/oauth/token",
                        json={
                            "grant_type": "authorization_code",
                            "code": c_bad_v,
                            "redirect_uri": ALLOWED_REDIRECT,
                            "client_id": "chatgpt-client",
                            "code_verifier": verifier,
                        },
                    )
                ).status_code == 400

                c_bad_r = await _issue_code()
                assert (
                    await client.post(
                        "/oauth/token",
                        json={
                            "grant_type": "authorization_code",
                            "code": c_bad_r,
                            "redirect_uri": "https://other.example/cb",
                            "client_id": "chatgpt-client",
                            "code_verifier": verifier,
                        },
                    )
                ).status_code == 400

                c_bad_cli = await _issue_code()
                assert (
                    await client.post(
                        "/oauth/token",
                        json={
                            "grant_type": "authorization_code",
                            "code": c_bad_cli,
                            "redirect_uri": ALLOWED_REDIRECT,
                            "client_id": "wrong-client",
                            "code_verifier": verifier,
                        },
                    )
                ).status_code == 400

                expired_code = McpAuthorizationCode(
                    code="mcp_code_expired_test",
                    session_id="unused",
                    client_id="chatgpt-client",
                    redirect_uri=ALLOWED_REDIRECT,
                    scope="openid",
                    code_challenge=challenge,
                    code_challenge_method="S256",
                    created_at=1000,
                    expires_at=2000,
                )
                await store.save_code(expired_code, 60)
                r_exp = await client.post(
                    "/oauth/token",
                    json={
                        "grant_type": "authorization_code",
                        "code": "mcp_code_expired_test",
                        "redirect_uri": ALLOWED_REDIRECT,
                        "client_id": "chatgpt-client",
                        "code_verifier": verifier,
                    },
                )
                assert r_exp.status_code == 400 and "expired" in r_exp.json()["error"].lower()

                # 9. Social PKCE flow (/oauth/login -> /oauth/callback -> JSON /oauth/token) + cookie mismatch guard
                client.cookies.delete(MCP_SESSION_COOKIE)
                r_start = await client.get("/oauth/login", params={"provider": "google", "return_to": return_to_url})
                assert r_start.status_code == 302
                assert SUPABASE_FLOW_COOKIE in r_start.headers.get("set-cookie", "")

                # Wrong flow query param with valid cookie -> 400
                r_bad_cb = await client.get("/oauth/callback", params={"code": "supa-code", "flow": "other-flow"})
                assert r_bad_cb.status_code == 400

                # Re-start valid flow & complete callback
                r_start2 = await client.get("/oauth/login", params={"provider": "google", "return_to": return_to_url})
                flow_id2 = parse_qs(urlsplit(parse_qs(urlsplit(r_start2.headers["location"]).query)["redirect_to"][0]).query)["flow"][0]
                r_cb_ok = await client.get("/oauth/callback", params={"code": "supa-code", "flow": flow_id2})
                assert r_cb_ok.status_code == 302
                r_auth2 = await client.get("/oauth/authorize", params=auth_params)
                assert r_auth2.status_code == 302
                code2 = parse_qs(urlsplit(r_auth2.headers["location"]).query)["code"][0]
                r_tok_json = await client.post(
                    "/oauth/token",
                    json={
                        "grant_type": "authorization_code",
                        "code": code2,
                        "redirect_uri": ALLOWED_REDIRECT,
                        "client_id": "chatgpt-client",
                        "code_verifier": verifier,
                    },
                )
                assert r_tok_json.status_code == 200
                assert r_tok_json.json()["access_token"] == "supa-pkce-tok"

                # 10. Refresh token active (200) vs deactivated (401)
                r_ref_ok = await client.post(
                    "/oauth/token",
                    data={"grant_type": "refresh_token", "refresh_token": "supa-active-ref"},
                )
                assert r_ref_ok.status_code == 200
                r_ref_deact = await client.post(
                    "/oauth/token",
                    data={"grant_type": "refresh_token", "refresh_token": "supa-deact-ref"},
                )
                assert r_ref_deact.status_code == 401

                # 11. Deactivated user with existing session rejected at /oauth/authorize (401)
                from app.mcp.oauth import create_mcp_oauth_session
                deact_sess = await create_mcp_oauth_session(
                    store,
                    access_token="supa-deact-tok",
                    refresh_token="supa-deact-ref",
                    user_id=str(uid_deact),
                    user_email=f"d_{tag}@test.local",
                    expires_in_seconds=3600,
                )
                client.cookies.set(MCP_SESSION_COOKIE, deact_sess.id)
                r_auth_deact = await client.get("/oauth/authorize", params=auth_params)
                assert r_auth_deact.status_code == 401
                assert await store.get_session(deact_sess.id) is None

                # 12. Rate limits enforced on /oauth/login/password (10/min) and /oauth/token (20/min)
                limiter.reset()
                pw_statuses = [
                    (
                        await client.post(
                            "/oauth/login/password",
                            headers={"X-CSRF-Token": "bad"},
                            json={"email": "x", "password": "y", "return_to": return_to_url},
                        )
                    ).status_code
                    for _ in range(11)
                ]
                assert 429 in pw_statuses
                tok_statuses = [
                    (await client.post("/oauth/token", json={"grant_type": "unknown"})).status_code
                    for _ in range(21)
                ]
                assert 429 in tok_statuses
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_([ws1, ws2])))
            await cleanup.execute(delete(User).where(User.id.in_([uid_active, uid_deact])))
            await cleanup.commit()
        limiter.reset()
        await dispose_engine()
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_mcp_all_11_tools_cross_user_rejection_and_deactivated_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", "phase8-mcp-oauth-jwt-secret-0123456789abcdef")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()
    limiter.reset()

    from app.main import create_app

    app = create_app(_make_settings(llm_provider="fake"))

    tag = uuid.uuid4().hex[:8]
    uid_a = uuid.UUID(f"82000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_b = uuid.UUID(f"82000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_deact = uuid.UUID(f"82000003-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    group_id = uuid.uuid4()
    chal_id = uuid.uuid4()
    ws_ids = [f"ws-mcp-{i}-{tag}" for i in range(3)]

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=uid_a, email=f"ma_{tag}@test.local", username=f"ma_{tag}", role=UserRole.MEMBER),
                    User(id=uid_b, email=f"mb_{tag}@test.local", username=f"mb_{tag}", role=UserRole.MEMBER),
                    User(
                        id=uid_deact,
                        email=f"md_{tag}@test.local",
                        username=f"md_{tag}",
                        role=UserRole.MEMBER,
                        deactivated_at=dt.datetime(2026, 3, 1, 0, 0),
                    ),
                    Workspace(id=ws_ids[0], name="WA", owner_id=uid_a),
                    Workspace(id=ws_ids[1], name="WB", owner_id=uid_b),
                    Workspace(id=ws_ids[2], name="WD", owner_id=uid_deact),
                    CommunityGroup(id=group_id, name=f"mcp_grp_{tag}", owner_id=uid_a),
                    Challenge(
                        id=chal_id,
                        group_id=group_id,
                        creator_id=uid_a,
                        title="MCP Active Challenge",
                        status=ChallengeStatus.ACTIVE,
                    ),
                    ChallengeParticipation(
                        challenge_id=chal_id,
                        user_id=uid_a,
                        status=ParticipationStatus.JOINED,
                    ),
                ]
            )
            await session.commit()

        with respx.mock(assert_all_mocked=True) as mock_http:
            mock_http.get(f"{SUPA_URL}/auth/v1/user").mock(
                side_effect=lambda req: httpx.Response(
                    200,
                    json={
                        "id": str(uid_deact if "deact" in req.headers.get("authorization", "") else uid_a),
                        "email": f"ma_{tag}@test.local",
                    },
                )
            )

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=PUBLIC_BASE,
            ) as client:
                auth_a = {"Authorization": "Bearer supa-tok-user-a"}
                auth_deact = {"Authorization": "Bearer supa-tok-deact"}
                auth_sk = {"Authorization": f"Bearer {SERVICE_KEY}", "x-steadyai-user-id": str(uid_a)}

                # Unauth challenge header & octet-stream initialize
                r_unauth = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
                assert r_unauth.status_code == 401
                assert "resource_metadata=" in r_unauth.headers.get("www-authenticate", "")

                r_oct = await client.post(
                    "/mcp",
                    content=b'{"jsonrpc":"2.0","id":1,"method":"initialize"}',
                    headers={"Content-Type": "application/octet-stream"},
                )
                assert r_oct.status_code == 200
                assert r_oct.json()["result"]["serverInfo"]["name"] == "steadyai-mcp"

                # Deactivated user rejected at tool call (user-token & service-key hint)
                r_deact_tok = await client.post(
                    "/mcp",
                    headers=auth_deact,
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "steadyai.get_current_user_context", "arguments": {}}},
                )
                assert r_deact_tok.status_code == 401

                r_deact_sk = await client.post(
                    "/mcp",
                    headers={"Authorization": f"Bearer {SERVICE_KEY}", "x-steadyai-user-id": str(uid_deact)},
                    json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "steadyai.get_current_user_context", "arguments": {}}},
                )
                assert r_deact_sk.status_code == 401

                r_bad_uuid_sk = await client.post(
                    "/mcp",
                    headers={"Authorization": f"Bearer {SERVICE_KEY}", "x-steadyai-user-id": "not-a-uuid"},
                    json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "steadyai.get_current_user_context", "arguments": {}}},
                )
                assert r_bad_uuid_sk.status_code == 401

                async def _call(name: str, args: dict[str, Any], hdrs: dict[str, str] = auth_a) -> dict[str, Any]:
                    resp = await client.post(
                        "/mcp",
                        headers=hdrs,
                        json={
                            "jsonrpc": "2.0",
                            "id": 99,
                            "method": "tools/call",
                            "params": {"name": name, "arguments": args},
                        },
                    )
                    assert resp.status_code == 200, resp.text
                    return resp.json()  # type: ignore[no-any-return]

                # Cross-user spoofing rejected on EVERY user-scoped tool (user-token & service-key)
                spoof_cases: list[tuple[str, dict[str, Any]]] = [
                    ("steadyai.get_user_summary", {"profile": {"userId": str(uid_b)}}),
                    ("steadyai.workout_coach", {"prompt": "quick workout", "userId": str(uid_b)}),
                    ("steadyai.log_workout_session", {"userId": str(uid_b), "sessionId": "s1", "totalDurationMinutes": 20, "completedExercises": 3, "totalExercises": 3}),
                    ("steadyai.get_current_user_context", {"userId": str(uid_b)}),
                    ("steadyai.create_checkin_post", {"userId": str(uid_b), "content": "spoof"}),
                    ("steadyai.update_workout_preferences", {"userId": str(uid_b), "preferredDurationMinutes": 15}),
                    ("steadyai.nutrition_coach", {"userId": str(uid_b), "mealText": "banana"}),
                    ("steadyai.log_nutrition_intake", {"userId": str(uid_b), "mealText": "banana"}),
                ]
                for tool_name, spoof_args in spoof_cases:
                    out = await _call(tool_name, spoof_args, auth_a)
                    assert "error" in out and out["error"]["code"] == -32000, f"Expected reject for {tool_name}: {out}"
                # Service-key mode also forbids userId in tool arguments
                out_sk_arg = await _call("steadyai.get_current_user_context", {"userId": str(uid_b)}, auth_sk)
                assert "error" in out_sk_arg and out_sk_arg["error"]["code"] == -32000

                # Happy path conformance across ALL 11 tools
                t1 = await _call("steadyai.get_user_summary", {"profile": {"userId": str(uid_a), "primaryGoal": "strength"}})
                assert t1["result"]["structuredContent"]["userId"] == str(uid_a)

                t2 = await _call("steadyai.ask_agent", {"agentType": "HABIT_COACH", "prompt": "Help me reset after missed check-ins"})
                assert "result" in t2 and t2["result"]["content"][0]["type"] == "text"

                t3 = await _call("steadyai.educator_help", {"userQuestion": "Why does protein timing help?"})
                assert t3["result"]["structuredContent"]["mode"] == "lesson"

                t4 = await _call("steadyai.update_workout_preferences", {"preferredDurationMinutes": 20, "preferredImpact": "LOW", "equipment": "NONE", "autoPostCheckIn": True})
                assert t4["result"]["structuredContent"]["userId"] == str(uid_a)

                t5 = await _call("steadyai.log_workout_session", {"sessionId": f"mcp-sess-{tag}", "totalDurationMinutes": 20, "completedExercises": 5, "totalExercises": 5, "feedback": "JUST_RIGHT"})
                assert t5["result"]["structuredContent"]["success"] is True

                t6 = await _call("steadyai.workout_coach", {"prompt": "20 minute workout"})
                assert t6["result"]["structuredContent"]["userId"] == str(uid_a)
                assert t6["result"]["structuredContent"]["latestSession"]["sessionId"] == f"mcp-sess-{tag}"

                t7 = await _call("steadyai.get_current_user_context", {})
                assert t7["result"]["structuredContent"] == {"userId": str(uid_a), "source": "authenticated-token"}

                t8 = await _call("steadyai.generate_checkin_draft", {"totalDurationMinutes": 20, "completedExercises": 5, "totalExercises": 5, "feedback": "JUST_RIGHT"})
                assert "Workout CHECK_IN:" in t8["result"]["structuredContent"]["content"]

                t9 = await _call("steadyai.create_checkin_post", {"content": "Finished my MCP workout!"})
                assert t9["result"]["structuredContent"]["type"] == "CHECK_IN"

                t10 = await _call("steadyai.nutrition_coach", {"mealText": "grilled chicken salad", "action": "HIGH_PROTEIN"})
                assert t10["result"]["structuredContent"]["userId"] == str(uid_a)

                t11 = await _call("steadyai.log_nutrition_intake", {"mealText": "oatmeal with berries"})
                assert t11["result"]["structuredContent"]["userId"] == str(uid_a)

                # Confirm service-key mode resolves x-steadyai-user-id cleanly
                sk_ok = await _call("steadyai.get_current_user_context", {}, auth_sk)
                assert sk_ok["result"]["structuredContent"] == {"userId": str(uid_a), "source": "authenticated-token"}

                # Confirm zero writes ever touched uid_b
                async with factory() as verify:
                    assert list((await verify.scalars(select(HealthRecord).where(HealthRecord.user_id == uid_b))).all()) == []
                    assert list((await verify.scalars(select(NutritionEntry).where(NutritionEntry.user_id == uid_b))).all()) == []
                    assert list((await verify.scalars(select(Post).where(Post.author_id == uid_b))).all()) == []
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(Post).where(Post.author_id.in_([uid_a, uid_b])))
            await cleanup.execute(delete(ChallengeParticipation).where(ChallengeParticipation.challenge_id == chal_id))
            await cleanup.execute(delete(Challenge).where(Challenge.id == chal_id))
            await cleanup.execute(delete(CommunityGroup).where(CommunityGroup.id == group_id))
            await cleanup.execute(delete(HealthRecord).where(HealthRecord.user_id.in_([uid_a, uid_b])))
            await cleanup.execute(delete(NutritionEntry).where(NutritionEntry.user_id.in_([uid_a, uid_b])))
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await cleanup.execute(delete(User).where(User.id.in_([uid_a, uid_b, uid_deact])))
            await cleanup.commit()
        limiter.reset()
        await dispose_engine()
        get_settings.cache_clear()
