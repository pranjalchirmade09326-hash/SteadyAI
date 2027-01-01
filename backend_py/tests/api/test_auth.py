from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from sqlalchemy import delete, select

from app.core import security as core_security
from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import verify_jwt
from app.main import create_app
from app.models.user import User, Workspace, WorkspaceMember

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase3-auth-test-jwt-secret-0123456789"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def auth_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_app_env = os.environ.get("APP_ENV")
    old_db_url = os.environ.get("DATABASE_URL")
    old_jwt = os.environ.get("JWT_SECRET")
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    get_settings.cache_clear()
    await dispose_engine()

    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in (("APP_ENV", old_app_env), ("DATABASE_URL", old_db_url), ("JWT_SECRET", old_jwt)):
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


async def _cleanup_users_by_email(emails: list[str]) -> None:
    if not emails:
        return
    factory = get_session_factory()
    async with factory() as session:
        user_ids = list((await session.scalars(select(User.id).where(User.email.in_(emails)))).all())
        if user_ids:
            await session.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(user_ids)))
            await session.execute(delete(Workspace).where(Workspace.owner_id.in_(user_ids)))
            await session.execute(delete(User).where(User.id.in_(user_ids)))
            await session.commit()


def _make_auth_app(
    *,
    google_client_id: str = "google-client-id-123",
    google_client_secret: str = "google-client-secret-456",
) -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            GOOGLE_CLIENT_ID=google_client_id,
            GOOGLE_CLIENT_SECRET=google_client_secret,
            ALLOW_DEV_AUTH=False,
        )
    )


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping auth DB tests")
async def test_f2_register_forces_member_and_validates_inputs(auth_db_env: None) -> None:
    del auth_db_env
    tag = uuid.uuid4().hex[:8]
    email = f"RegUser_{tag}@Example.Test"
    normalized_email = email.lower()
    created_emails = [normalized_email]
    app = _make_auth_app()

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            bad_email = await client.post("/api/auth/register", json={"email": "  ", "password": "Password123!"})
            assert bad_email.status_code == 400
            assert bad_email.json() == {"error": "Email is required", "message": "Email is required"}

            short_pw = await client.post("/api/auth/register", json={"email": email, "password": "short"})
            assert short_pw.status_code == 400
            assert short_pw.json() == {
                "error": "Password must be at least 8 characters long",
                "message": "Password must be at least 8 characters long",
            }

            missing_pw = await client.post("/api/auth/register", json={"email": email})
            assert missing_pw.status_code == 400
            assert missing_pw.json()["error"] == "Password must be at least 8 characters long"

            # F2: client role escalation attempt ("COACH") must yield MEMBER
            ok = await client.post(
                "/api/auth/register",
                json={"email": email, "password": "Password123!", "name": "Reg User", "role": "COACH"},
            )
            assert ok.status_code == 201
            body = ok.json()
            assert body["user"]["email"] == normalized_email
            assert body["user"]["name"] == "Reg User"
            assert body["user"]["displayName"] == "Reg User"
            assert body["user"]["role"] == "MEMBER"

            claims = verify_jwt(body["token"], secret=TEST_JWT_SECRET)
            assert claims.sub == body["user"]["id"]
            assert claims.email == normalized_email
            assert claims.role == "MEMBER"
            assert claims.workspace_id is not None

            dup = await client.post("/api/auth/register", json={"email": normalized_email, "password": "Password123!"})
            assert dup.status_code == 409
            assert dup.json() == {"error": "Conflict", "message": "An account with this email already exists"}

        factory = get_session_factory()
        async with factory() as session:
            db_user = await session.scalar(select(User).where(User.email == normalized_email))
            assert db_user is not None
            assert db_user.role.value == "MEMBER"
            assert db_user.onboarding_completed is True
            ws_member = await session.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == db_user.id))
            assert ws_member is not None
            assert ws_member.role.value == "MEMBER"
    finally:
        await _cleanup_users_by_email(created_emails)


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping auth login DB tests")
async def test_f1_login_requires_password_timing_path_and_401_shapes(
    auth_db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del auth_db_env
    tag = uuid.uuid4().hex[:8]
    email = f"login_{tag}@example.test"
    created_emails = [email]
    app = _make_auth_app()

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            reg = await client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Lin"})
            assert reg.status_code == 201

            # F1: omitted / empty password returns 400
            no_pw = await client.post("/api/auth/login", json={"email": email})
            assert no_pw.status_code == 400
            assert no_pw.json() == {"error": "Password is required", "message": "Password is required"}

            empty_pw = await client.post("/api/auth/login", json={"email": email, "password": ""})
            assert empty_pw.status_code == 400
            assert empty_pw.json() == {"error": "Password is required", "message": "Password is required"}

            no_email = await client.post("/api/auth/login", json={"password": "Password123!"})
            assert no_email.status_code == 400
            assert no_email.json() == {"error": "Email is required", "message": "Email is required"}

            # Unknown user still runs verify_password against DUMMY_PASSWORD_HASH (timing parity)
            dummy_calls: list[tuple[str, str]] = []
            real_verify = core_security.verify_password

            def spy_verify(password: str, stored_hash: str) -> bool:
                dummy_calls.append((password, stored_hash))
                return real_verify(password, stored_hash)

            monkeypatch.setattr(core_security, "verify_password", spy_verify)

            unknown = await client.post(
                "/api/auth/login",
                json={"email": f"missing_{tag}@example.test", "password": "Password123!"},
            )
            assert unknown.status_code == 401
            assert unknown.json() == {"error": "Unauthorized", "message": "Invalid email or password"}
            assert len(dummy_calls) == 1
            assert dummy_calls[0][1] == core_security.DUMMY_PASSWORD_HASH

            wrong = await client.post("/api/auth/login", json={"email": email, "password": "WrongPassword!"})
            assert wrong.status_code == 401
            assert wrong.json() == {"error": "Unauthorized", "message": "Invalid email or password"}

            ok = await client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
            assert ok.status_code == 200
            data = ok.json()
            assert data["user"] == {
                "id": reg.json()["user"]["id"],
                "email": email,
                "name": "Lin",
                "displayName": "Lin",
                "role": "MEMBER",
            }
            claims = verify_jwt(data["token"], secret=TEST_JWT_SECRET)
            assert claims.role == "MEMBER"
            assert claims.workspace_id is not None

            # /auth/me 401 shapes + valid profile
            me_missing = await client.get("/api/auth/me")
            assert me_missing.status_code == 401
            assert me_missing.json() == {"error": "Missing Bearer token"}

            me_bad = await client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
            assert me_bad.status_code == 401
            assert me_bad.json() == {"error": "Unauthorized"}

            me_ok = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['token']}"})
            assert me_ok.status_code == 200
            assert me_ok.json() == {
                "user": {
                    "id": reg.json()["user"]["id"],
                    "email": email,
                    "name": "Lin",
                    "displayName": "Lin",
                    "role": "MEMBER",
                    "workspaceId": claims.workspace_id,
                }
            }
    finally:
        await _cleanup_users_by_email(created_emails)


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping Google auth DB tests")
async def test_google_callback_flows_and_security_checks(auth_db_env: None) -> None:
    del auth_db_env
    tag = uuid.uuid4().hex[:8]
    id_email = f"g_id_{tag}@example.test"
    code_email = f"g_code_{tag}@example.test"
    created_emails = [id_email, code_email]

    # Missing required params returns 400 before server OAuth config 503; valid shape returns 503 when unset
    unconfigured_app = _make_auth_app(google_client_id="", google_client_secret="")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=unconfigured_app),
        base_url="http://testserver",
    ) as client:
        missing_params = await client.post("/api/auth/google/callback", json={})
        assert missing_params.status_code == 400
        partial_params = await client.post("/api/auth/google/callback", json={"code": "only-code"})
        assert partial_params.status_code == 400
        unconf = await client.post("/api/auth/google/callback", json={"idToken": "tok"})
        assert unconf.status_code == 503
        assert unconf.json() == {"error": "Google OAuth is not configured on the server."}

    app = _make_auth_app()
    try:
        with respx.mock(assert_all_called=False) as mock_http:
            # 1) Wrong aud rejected (401)
            mock_http.get("https://oauth2.googleapis.com/tokeninfo").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "sub": "g-sub-1",
                        "email": id_email,
                        "email_verified": True,
                        "aud": "wrong-client-id",
                    },
                )
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                wrong_aud = await client.post("/api/auth/google/callback", json={"idToken": "tok-wrong-aud"})
                assert wrong_aud.status_code == 401
                assert wrong_aud.json() == {"error": "Google ID token audience mismatch"}

            # 2) Unverified email rejected (401) for False, "false", and 1
            for unverified_val in (False, "false", 1):
                mock_http.get("https://oauth2.googleapis.com/tokeninfo").mock(
                    return_value=httpx.Response(
                        200,
                        json={
                            "sub": "g-sub-2",
                            "email": id_email,
                            "email_verified": unverified_val,
                            "aud": "google-client-id-123",
                        },
                    )
                )
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://testserver",
                ) as client:
                    unverified = await client.post("/api/auth/google/callback", json={"idToken": "tok-unverified"})
                    assert unverified.status_code == 401
                    assert unverified.json() == {"error": "Google account email is not verified"}

            # 3) Valid {idToken} with boolean email_verified=True creates user + workspace + JWT claims
            mock_http.get("https://oauth2.googleapis.com/tokeninfo").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "sub": f"sub-{tag}",
                        "email": id_email,
                        "email_verified": True,
                        "aud": "google-client-id-123",
                        "name": "Google Android",
                    },
                )
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                ok_bool = await client.post("/api/auth/google/callback", json={"idToken": "valid-id-tok-1"})
                assert ok_bool.status_code == 200
                body1 = ok_bool.json()
                assert set(body1.keys()) == {"token", "userId"}
                claims1 = verify_jwt(body1["token"], secret=TEST_JWT_SECRET)
                assert claims1.sub == body1["userId"]
                assert claims1.email == id_email
                assert claims1.role == "MEMBER"
                assert claims1.workspace_id is not None

            # 4) Valid {idToken} with string email_verified="true" succeeds and reuses same workspace
            mock_http.get("https://oauth2.googleapis.com/tokeninfo").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "sub": f"sub-{tag}",
                        "email": id_email,
                        "email_verified": "true",
                        "aud": "google-client-id-123",
                        "name": "Google Android",
                    },
                )
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                ok_str = await client.post("/api/auth/google/callback", json={"idToken": "valid-id-tok-2"})
                assert ok_str.status_code == 200
                body2 = ok_str.json()
                assert body2["userId"] == body1["userId"]
                claims2 = verify_jwt(body2["token"], secret=TEST_JWT_SECRET)
                assert claims2.workspace_id == claims1.workspace_id

            # 4b) Upstream Google token exchange error body is sanitized (not leaked to client)
            mock_http.post("https://oauth2.googleapis.com/token").mock(
                return_value=httpx.Response(400, text='{"error":"invalid_grant","secret_detail":"do-not-leak"}')
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                bad_exchange = await client.post(
                    "/api/auth/google/callback",
                    json={"code": "bad-code", "redirectUri": "http://localhost:3001/auth/callback"},
                )
                assert bad_exchange.status_code == 401
                assert bad_exchange.json() == {"error": "Google token exchange failed"}
                assert "do-not-leak" not in bad_exchange.text

            # 5) Valid {code, redirectUri} authorization-code flow
            mock_http.post("https://oauth2.googleapis.com/token").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "access_token": "goog-acc",
                        "id_token": "exchanged-id-token",
                        "token_type": "Bearer",
                        "expires_in": 3600,
                    },
                )
            )
            mock_http.get("https://oauth2.googleapis.com/tokeninfo").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "sub": f"sub-code-{tag}",
                        "email": code_email,
                        "email_verified": "true",
                        "aud": "google-client-id-123",
                        "name": "Google Web",
                    },
                )
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                ok_code = await client.post(
                    "/api/auth/google/callback",
                    json={"code": "auth-code-123", "redirectUri": "http://localhost:3001/auth/callback"},
                )
                assert ok_code.status_code == 200
                body3 = ok_code.json()
                claims3 = verify_jwt(body3["token"], secret=TEST_JWT_SECRET)
                assert claims3.email == code_email
                assert claims3.role == "MEMBER"
                assert claims3.workspace_id is not None

                # Passwordless login attempt for Google-only user must fail 401 and NOT bypass scrypt
                pw_try = await client.post(
                    "/api/auth/login",
                    json={"email": code_email, "password": "SomePassword123!"},
                )
                assert pw_try.status_code == 401
    finally:
        await _cleanup_users_by_email(created_emails)


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping auth rate limit DB tests")
async def test_auth_login_and_register_rate_limit_429(auth_db_env: None) -> None:
    del auth_db_env
    tag = uuid.uuid4().hex[:8]
    app = _make_auth_app()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        for i in range(10):
            r_login = await client.post(
                "/api/auth/login",
                json={"email": f"rl_{tag}@example.test", "password": "Password123!"},
            )
            assert r_login.status_code == 401, f"login attempt {i + 1} unexpected status {r_login.status_code}"

        blocked_login = await client.post(
            "/api/auth/login",
            json={"email": f"rl_{tag}@example.test", "password": "Password123!"},
        )
        assert blocked_login.status_code == 429
        assert blocked_login.json() == {"error": "Rate limit exceeded"}

        for i in range(10):
            r_reg = await client.post(
                "/api/auth/register",
                json={"email": f"rlreg_{tag}_{i}@example.test", "password": "short"},
            )
            assert r_reg.status_code == 400, f"register attempt {i + 1} unexpected status {r_reg.status_code}"

        blocked_reg = await client.post(
            "/api/auth/register",
            json={"email": f"rlreg_{tag}_11@example.test", "password": "short"},
        )
        assert blocked_reg.status_code == 429
        assert blocked_reg.json() == {"error": "Rate limit exceeded"}
