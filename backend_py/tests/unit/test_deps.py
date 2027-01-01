from __future__ import annotations

from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import dispose_engine, get_engine
from app.core.deps import CurrentUser, authenticate, optional_auth, require_assigned_coach, require_role
from app.core.security import sign_jwt


def _build_deps_test_app() -> FastAPI:
    app = FastAPI()

    @app.get("/me")
    async def get_me(user: Annotated[CurrentUser, Depends(authenticate)]) -> dict[str, object]:
        return {"userId": user.user_id, "role": user.role, "workspaceId": user.workspace_id}

    @app.get("/optional")
    async def get_optional(user: Annotated[CurrentUser | None, Depends(optional_auth)]) -> dict[str, object]:
        return {"userId": user.user_id if user else None}

    @app.get("/coach-only")
    async def coach_only(user: Annotated[CurrentUser, Depends(require_role("COACH"))]) -> dict[str, object]:
        return {"userId": user.user_id, "role": user.role}

    return app


def test_db_import_is_lazy_and_errors_without_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        get_engine()


@pytest.mark.asyncio
async def test_dispose_engine_noop_when_uninitialized() -> None:
    await dispose_engine()


def test_dev_header_gating_default_and_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    monkeypatch.setenv("JWT_SECRET", "s" * 32)
    get_settings.cache_clear()

    client = TestClient(_build_deps_test_app())
    assert client.get("/me", headers={"x-test-user-id": "dev-1"}).status_code == 401

    monkeypatch.setenv("ALLOW_DEV_AUTH", "true")
    get_settings.cache_clear()
    resp = client.get("/me", headers={"x-test-user-id": "dev-1", "x-test-user-role": "COACH"})
    assert resp.status_code == 200
    assert resp.json() == {"userId": "dev-1", "role": "COACH", "workspaceId": None}

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5432/db")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("API_KEY_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://api.example.com")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "true")
    get_settings.cache_clear()
    assert client.get("/me", headers={"x-test-user-id": "dev-1"}).status_code == 401


def test_require_role_admin_bypass_and_optional_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    monkeypatch.setenv("JWT_SECRET", "t" * 32)
    get_settings.cache_clear()

    async def _always_active(_user_id: str) -> bool:
        return True

    monkeypatch.setattr("app.core.deps._is_user_active", _always_active)

    client = TestClient(_build_deps_test_app())
    member_tok = sign_jwt("m-1", role="MEMBER", workspace_id="ws-1")
    coach_tok = sign_jwt("c-1", role="COACH", workspace_id="ws-2")
    admin_tok = sign_jwt("a-1", role="ADMIN", workspace_id="ws-3")

    assert client.get("/coach-only", headers={"Authorization": f"Bearer {member_tok}"}).status_code == 403
    assert client.get("/coach-only", headers={"Authorization": f"Bearer {coach_tok}"}).status_code == 200
    assert client.get("/coach-only", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200

    assert client.get("/optional").json() == {"userId": None}
    assert client.get("/optional", headers={"Authorization": "Bearer invalid"}).json() == {"userId": None}
    assert client.get("/optional", headers={"Authorization": f"Bearer {member_tok}"}).json() == {"userId": "m-1"}


def test_require_role_workspace_fallback_when_jwt_omits_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    monkeypatch.setenv("JWT_SECRET", "u" * 32)
    get_settings.cache_clear()

    class _DummySessionCtx:
        async def __aenter__(self) -> object:
            return object()

        async def __aexit__(self, *args: object) -> None:
            return None

    async def fake_resolve(_session: object, _user_id: str) -> tuple[str, str]:
        return "ws-resolved", "COACH"

    async def _always_active(_user_id: str) -> bool:
        return True

    monkeypatch.setattr("app.core.deps._is_user_active", _always_active)
    monkeypatch.setattr("app.core.deps.get_session_factory", lambda: _DummySessionCtx)
    monkeypatch.setattr("app.core.deps.resolve_user_workspace", fake_resolve)

    client = TestClient(_build_deps_test_app())
    tok_no_role = sign_jwt("c-2")
    resp = client.get("/coach-only", headers={"Authorization": f"Bearer {tok_no_role}"})
    assert resp.status_code == 200
    assert resp.json() == {"userId": "c-2", "role": "COACH"}


@pytest.mark.asyncio
async def test_resolve_user_workspace_rejects_invalid_uuid() -> None:
    from unittest.mock import AsyncMock

    from app.core.deps import resolve_user_workspace

    session = AsyncMock()
    with pytest.raises(ValueError, match="badly formed hexadecimal UUID string"):
        await resolve_user_workspace(session, "not-a-uuid")
    session.scalar.assert_not_called()


def test_require_assigned_coach_unit_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.errors import register_exception_handlers

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    monkeypatch.setenv("JWT_SECRET", "v" * 32)
    get_settings.cache_clear()

    async def _always_active(_user_id: str) -> bool:
        return True

    monkeypatch.setattr("app.core.deps._is_user_active", _always_active)

    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/no-param")
    async def no_param(user: Annotated[CurrentUser, Depends(require_assigned_coach("id"))]) -> dict[str, str]:
        return {"userId": user.user_id}

    @app.get("/members/{id}/reports")
    async def member_reports(user: Annotated[CurrentUser, Depends(require_assigned_coach("id"))]) -> dict[str, str]:
        return {"userId": user.user_id}

    client = TestClient(app)
    coach_tok = sign_jwt("00000000-0000-4000-8000-000000000001", role="COACH")
    member_tok = sign_jwt("00000000-0000-4000-8000-000000000002", role="MEMBER")
    admin_tok = sign_jwt("00000000-0000-4000-8000-000000000003", role="ADMIN")

    r_missing = client.get("/no-param", headers={"Authorization": f"Bearer {coach_tok}"})
    assert r_missing.status_code == 400
    assert "Missing required route parameter: id" in r_missing.json()["message"]

    r_member = client.get(
        "/members/00000000-0000-4000-8000-000000000009/reports",
        headers={"Authorization": f"Bearer {member_tok}"},
    )
    assert r_member.status_code == 403

    r_bad_uuid = client.get("/members/not-a-uuid/reports", headers={"Authorization": f"Bearer {coach_tok}"})
    assert r_bad_uuid.status_code == 403
    assert r_bad_uuid.json()["message"] == "Member not assigned to this coach"

    r_admin = client.get(
        "/members/not-a-uuid/reports",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert r_admin.status_code == 200
