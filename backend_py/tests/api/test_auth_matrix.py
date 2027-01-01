from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.core.config import Settings
from app.core.db import get_db
from app.main import create_app

RouteKey = tuple[str, str]

# Reviewed against hardened Node src/routes/*.ts preHandlers.
PUBLIC_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("GET", "/"),
        ("GET", "/.well-known/openai-apps-challenge"),
        ("GET", "/media/exercises/{asset}"),
        ("GET", "/api/health"),
        ("GET", "/api/health/connect/record-types"),
        ("GET", "/api/store/products"),
        ("GET", "/api/store/products/{product_id}"),
        ("POST", "/api/auth/register"),
        ("POST", "/api/auth/login"),
        ("POST", "/api/auth/google/callback"),
        # Phase 8 public MCP & OAuth discovery/metadata (root + /api alias per Q10)
        ("GET", "/apps/manifest"),
        ("GET", "/api/apps/manifest"),
        ("GET", "/mcp"),
        ("GET", "/api/mcp"),
        ("GET", "/.well-known/oauth-protected-resource"),
        ("GET", "/api/.well-known/oauth-protected-resource"),
        ("GET", "/.well-known/oauth-protected-resource/mcp"),
        ("GET", "/api/.well-known/oauth-protected-resource/mcp"),
        ("GET", "/.well-known/oauth-authorization-server"),
        ("GET", "/api/.well-known/oauth-authorization-server"),
        ("GET", "/.well-known/oauth-authorization-server/mcp"),
        ("GET", "/api/.well-known/oauth-authorization-server/mcp"),
        ("GET", "/.well-known/openid-configuration"),
        ("GET", "/api/.well-known/openid-configuration"),
        ("GET", "/mcp/.well-known/openid-configuration"),
        ("GET", "/api/mcp/.well-known/openid-configuration"),
    }
)

# Publicly readable without Bearer token; enriches response when token is provided (Node optionalAuthenticateRequest).
OPTIONAL_AUTH_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("GET", "/api/challenges"),
        ("GET", "/api/challenges/{challenge_id}"),
        ("POST", "/api/assistant/message"),
    }
)

# OAuth flow endpoints guarded by allowlist, CSRF cookie, PKCE S256, and atomic single-use Redis state.
OAUTH_FLOW_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("GET", "/oauth/authorize"),
        ("GET", "/api/oauth/authorize"),
        ("GET", "/oauth/login"),
        ("GET", "/api/oauth/login"),
        ("POST", "/oauth/login/password"),
        ("POST", "/api/oauth/login/password"),
        ("GET", "/oauth/callback"),
        ("GET", "/api/oauth/callback"),
        ("POST", "/oauth/token"),
        ("POST", "/api/oauth/token"),
    }
)

# JSON-RPC MCP endpoints: discovery methods are public; ping, tools/call, and unknown methods require Bearer auth.
MCP_JSONRPC_ROUTES: frozenset[RouteKey] = frozenset(
    {
        ("POST", "/mcp"),
        ("POST", "/apps/mcp"),
        ("POST", "/api/mcp"),
        ("POST", "/api/apps/mcp"),
    }
)

AUTHENTICATED_ROUTES: frozenset[RouteKey] = frozenset(
    {
        # auth
        ("GET", "/api/auth/me"),
        # platform & onboarding (Divergence #10: onboarding requires Bearer auth when ALLOW_ANON_ONBOARDING=false)
        ("GET", "/api/platform/context"),
        ("POST", "/api/onboarding"),
        # user API keys & settings/password/delete
        ("GET", "/api/user/api-keys"),
        ("POST", "/api/user/api-keys"),
        ("GET", "/api/user/settings"),
        ("PATCH", "/api/user/settings"),
        ("POST", "/api/user/password"),
        ("POST", "/api/user/account/delete"),
        # admin / agentops
        ("GET", "/api/admin/agentops/runs"),
        ("POST", "/api/admin/users/{user_id}/role"),
        ("POST", "/api/admin/coach-assignments"),
        ("DELETE", "/api/admin/coach-assignments"),
        # challenges (write / authenticated actions)
        ("POST", "/api/challenges/{challenge_id}/join"),
        ("DELETE", "/api/challenges/{challenge_id}/join"),
        ("POST", "/api/challenges/check-in"),
        ("POST", "/api/challenges/enroll"),
        ("POST", "/api/challenges/weekly-reflection"),
        # daily wellness check-ins
        ("GET", "/api/check-ins"),
        ("POST", "/api/check-ins"),
        # community
        ("GET", "/api/community/feed"),
        ("POST", "/api/community/posts"),
        ("POST", "/api/community/posts/{post_id}/reactions"),
        ("DELETE", "/api/community/posts/{post_id}/reactions"),
        ("POST", "/api/community/daily-summary"),
        # nutrition
        ("POST", "/api/nutrition/ingest"),
        ("POST", "/api/nutrition/{entry_id}/images"),
        ("GET", "/api/nutrition/today"),
        ("GET", "/api/nutrition/entries"),
        ("GET", "/api/nutrition/goals"),
        ("POST", "/api/nutrition/goals"),
        # workouts
        ("GET", "/api/workouts/preferences"),
        ("POST", "/api/workouts/preferences"),
        ("GET", "/api/workouts/today"),
        ("GET", "/api/workouts/history"),
        ("GET", "/api/workouts/exercise-media"),
        ("POST", "/api/workouts"),
        ("POST", "/api/workouts/session-summary"),
        # health
        ("POST", "/api/health/connect/summary"),
        ("GET", "/api/health/vitals-summary"),
        # member & reports
        ("GET", "/api/member/dashboard"),
        ("POST", "/api/member/water"),
        ("GET", "/api/member/coach-feedback"),
        ("GET", "/api/reports/overview"),
        # coach
        ("GET", "/api/coach/roster"),
        ("GET", "/api/coach/review-queue"),
        ("GET", "/api/coach/feedback-queue"),
        ("POST", "/api/coach/feedback"),
        ("GET", "/api/coach/metrics"),
        ("GET", "/api/coach/members/{id}/reports"),
        # store
        ("GET", "/api/store/cart"),
        ("POST", "/api/store/cart"),
        ("PATCH", "/api/store/cart/{product_id}"),
        ("DELETE", "/api/store/cart/{product_id}"),
        ("GET", "/api/store/wishlist"),
        ("POST", "/api/store/wishlist"),
        ("DELETE", "/api/store/wishlist/{product_id}"),
        ("GET", "/api/store/orders/my"),
        ("POST", "/api/store/checkout"),
        ("POST", "/api/store/recommendations"),
        ("GET", "/api/store/coach-feedback/my"),
        ("POST", "/api/store/coach-feedback"),
        # Phase 6A agents, educator, MCP user summary
        ("POST", "/api/agents/respond"),
        ("POST", "/api/educator"),
        ("POST", "/api/mcp/user-summary"),
        # Phase 6B assistant
        ("GET", "/api/assistant/history"),
        ("GET", "/api/assistant/conversations"),
        # Phase 7 notifications
        ("GET", "/api/notifications"),
        ("POST", "/api/notifications/daily-check-in/schedule"),
        ("POST", "/api/notifications/replies/event"),
    }
)


class _EmptyResult:
    def all(self) -> list[Any]:
        return []

    def first(self) -> None:
        return None


class _FakeSession:
    async def scalars(self, *_args: object, **_kwargs: object) -> _EmptyResult:
        return _EmptyResult()

    async def scalar(self, *_args: object, **_kwargs: object) -> None:
        return None

    async def execute(self, *_args: object, **_kwargs: object) -> _EmptyResult:
        return _EmptyResult()


def _make_matrix_app() -> Any:
    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL="postgresql://u:p@localhost:5432/unused",
            JWT_SECRET="auth-matrix-secret-0123456789abcdef",
            ALLOW_DEV_AUTH=False,
            ALLOW_ANON_ONBOARDING=False,
        )
    )

    async def _fake_db() -> AsyncIterator[_FakeSession]:
        yield _FakeSession()

    app.dependency_overrides[get_db] = _fake_db
    return app


def _iter_api_routes(routes: list[Any], prefix: str = "") -> Iterator[tuple[str, str, APIRoute]]:
    for route in routes:
        if isinstance(route, APIRoute):
            for method in route.methods:
                if method != "HEAD":
                    yield method, prefix + route.path, route
        elif hasattr(route, "original_router") and hasattr(route, "include_context"):
            yield from _iter_api_routes(
                route.original_router.routes,
                prefix + str(route.include_context.prefix),
            )


def _collect_dep_names(dependant: Dependant) -> set[str]:
    names: set[str] = set()
    for dep in dependant.dependencies:
        fn = dep.call
        if fn is not None:
            names.add(getattr(fn, "__qualname__", getattr(fn, "__name__", repr(fn))))
        names |= _collect_dep_names(dep)
    return names


def test_every_route_is_classified_in_auth_matrix() -> None:
    app = _make_matrix_app()
    discovered: dict[RouteKey, set[str]] = {}
    for method, path, route in _iter_api_routes(list(app.routes)):
        discovered[(method, path)] = _collect_dep_names(route.dependant)

    classified_groups = (
        PUBLIC_ROUTES,
        OPTIONAL_AUTH_ROUTES,
        AUTHENTICATED_ROUTES,
        OAUTH_FLOW_ROUTES,
        MCP_JSONRPC_ROUTES,
    )
    # Ensure disjoint classification sets
    all_classified: set[RouteKey] = set()
    for group in classified_groups:
        overlap = all_classified & group
        assert not overlap, f"Routes classified in multiple auth matrix sets: {sorted(overlap)}"
        all_classified |= group

    unclassified = sorted(set(discovered) - all_classified)
    assert not unclassified, (
        "New FastAPI route(s) added without auth classification in tests/api/test_auth_matrix.py: "
        f"{unclassified}. Add each to PUBLIC_ROUTES, OPTIONAL_AUTH_ROUTES, AUTHENTICATED_ROUTES, "
        "OAUTH_FLOW_ROUTES, or MCP_JSONRPC_ROUTES."
    )

    stale = sorted(all_classified - set(discovered))
    assert not stale, (
        "Auth matrix in tests/api/test_auth_matrix.py lists route(s) no longer mounted on the app: "
        f"{stale}. Remove stale entries or restore the missing route."
    )

    for key in PUBLIC_ROUTES:
        deps = discovered[key]
        assert "authenticate" not in deps and "optional_auth" not in deps, (
            f"Public route {key} unexpectedly declares auth dependency: {sorted(deps)}"
        )

    for key in OPTIONAL_AUTH_ROUTES:
        deps = discovered[key]
        assert "optional_auth" in deps and "authenticate" not in deps, (
            f"Optional-auth route {key} must depend on optional_auth (not authenticate), got: {sorted(deps)}"
        )

    for key in AUTHENTICATED_ROUTES:
        deps = discovered[key]
        if key == ("POST", "/api/onboarding"):
            assert "optional_auth" in deps and "get_app_settings" in deps
        else:
            assert "authenticate" in deps, (
                f"Authenticated route {key} is missing Depends(authenticate) (via direct or role/coach guard): "
                f"{sorted(deps)}"
            )


@pytest.mark.asyncio
async def test_auth_matrix_runtime_401_enforcement() -> None:
    app = _make_matrix_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        for method, path in sorted(AUTHENTICATED_ROUTES):
            concrete_path = re.sub(r"\{[^}]+\}", "00000000-0000-4000-8000-000000000001", path)
            kw: dict[str, Any] = {"json": {}} if method in {"POST", "PUT", "PATCH", "DELETE"} else {}
            resp = await client.request(method, concrete_path, **kw)
            assert resp.status_code == 401, (
                f"Authenticated route {method} {path} returned {resp.status_code} instead of 401 without Bearer token: "
                f"{resp.text}"
            )
            assert resp.json() == {"error": "Missing Bearer token"}, (
                f"Authenticated route {method} {path} returned non-Node 401 payload: {resp.json()}"
            )

        for method, path in (
            ("POST", "/api/agents/respond"),
            ("POST", "/api/educator"),
            ("POST", "/api/mcp/user-summary"),
        ):
            bad_resp = await client.request(
                method,
                path,
                headers={"Authorization": "Bearer invalid-token"},
                json={},
            )
            assert bad_resp.status_code == 401, f"{method} {path} bad token returned {bad_resp.status_code}"
            assert bad_resp.json() == {"error": "Unauthorized"}, (
                f"{method} {path} bad token returned unexpected body: {bad_resp.json()}"
            )

        for method, path in sorted(PUBLIC_ROUTES | OPTIONAL_AUTH_ROUTES):
            concrete_path = re.sub(r"\{[^}]+\}", "00000000-0000-4000-8000-000000000001", path)
            kw = {"json": {}} if method in {"POST", "PUT", "PATCH", "DELETE"} else {}
            resp = await client.request(method, concrete_path, **kw)
            assert resp.status_code != 401, (
                f"Public/optional route {method} {path} unexpectedly returned 401 without Bearer token: {resp.text}"
            )

        # MCP JSON-RPC endpoints: initialize allowed without auth; ping & tools/call return 401 without Bearer token.
        for method, path in sorted(MCP_JSONRPC_ROUTES):
            r_init = await client.request(method, path, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            assert r_init.status_code == 200, f"{method} {path} initialize failed: {r_init.text}"
            r_ping = await client.request(method, path, json={"jsonrpc": "2.0", "id": 2, "method": "ping"})
            assert r_ping.status_code == 401, f"{method} {path} ping without auth returned {r_ping.status_code}"
            r_call = await client.request(
                method,
                path,
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "steadyai.ask_agent"}},
            )
            assert r_call.status_code == 401, f"{method} {path} tools/call without auth returned {r_call.status_code}"

        # Assistant optional-auth specifics: bad token falls back to guest (200), guest nutrition log returns 401.
        guest_bad_tok = await client.post(
            "/api/assistant/message",
            headers={"Authorization": "Bearer invalid-token"},
            json={"message": "simple habit check-in"},
        )
        assert guest_bad_tok.status_code == 200, guest_bad_tok.text
        assert guest_bad_tok.json()["agentRunId"] is None

        guest_nut_log = await client.post(
            "/api/assistant/message",
            json={"message": "Log my lunch: lemon herb chicken salad"},
        )
        assert guest_nut_log.status_code == 401, guest_nut_log.text
        assert guest_nut_log.json() == {"error": "Sign in is required to log nutrition."}

        for auth_path in (
            "/api/assistant/history",
            "/api/assistant/conversations",
            "/api/notifications",
        ):
            bad_tok_resp = await client.get(
                auth_path,
                headers={"Authorization": "Bearer invalid-token"},
            )
            assert bad_tok_resp.status_code == 401, f"{auth_path}: {bad_tok_resp.text}"
            assert bad_tok_resp.json() == {"error": "Unauthorized"}

        for notif_post_path in (
            "/api/notifications/daily-check-in/schedule",
            "/api/notifications/replies/event",
        ):
            bad_post_resp = await client.post(
                notif_post_path,
                headers={"Authorization": "Bearer invalid-token"},
                json={},
            )
            assert bad_post_resp.status_code == 401, f"{notif_post_path}: {bad_post_resp.text}"
            assert bad_post_resp.json() == {"error": "Unauthorized"}


@pytest.mark.asyncio
async def test_deactivated_and_deleted_users_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import uuid

    from sqlalchemy import delete

    from app.core.config import get_settings
    from app.core.db import dispose_engine, get_session_factory
    from app.core.security import sign_jwt
    from app.core.timeutil import utc_now
    from app.models.challenge import Challenge, CommunityGroup
    from app.models.enums import ChallengeStatus, UserRole
    from app.models.user import User

    test_db_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL is not set")

    secret = "auth-matrix-deactivated-secret-0123456789"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()

    tag = uuid.uuid4().hex[:8]
    active_uid = uuid.uuid4()
    deactivated_uid = uuid.uuid4()
    deleted_uid = uuid.uuid4()
    group_id = uuid.uuid4()
    challenge_id = uuid.uuid4()
    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=active_uid,
                    email=f"act_{tag}@test.local",
                    username=f"act_{tag}",
                    role=UserRole.MEMBER,
                ),
                User(
                    id=deactivated_uid,
                    email=f"deact_{tag}@test.local",
                    username=f"deact_{tag}",
                    role=UserRole.MEMBER,
                    deactivated_at=utc_now(),
                ),
                CommunityGroup(id=group_id, name=f"grp_{tag}", owner_id=active_uid),
                Challenge(
                    id=challenge_id,
                    group_id=group_id,
                    creator_id=active_uid,
                    title=f"ch_{tag}",
                    status=ChallengeStatus.ACTIVE,
                ),
            ]
        )
        await session.commit()

    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=test_db_url,
            JWT_SECRET=secret,
            ALLOW_DEV_AUTH=False,
        )
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            for bad_uid in (deactivated_uid, deleted_uid):
                tok = sign_jwt(str(bad_uid), role="MEMBER", secret=secret)
                headers = {"Authorization": f"Bearer {tok}"}

                req_resp = await client.get("/api/auth/me", headers=headers)
                assert req_resp.status_code == 401
                assert req_resp.json() == {"error": "Unauthorized"}

                c2a_cases: tuple[tuple[str, str], ...] = (
                    ("POST", f"/api/challenges/{challenge_id}/join"),
                    ("DELETE", f"/api/challenges/{challenge_id}/join"),
                    ("GET", "/api/check-ins"),
                    ("POST", "/api/check-ins"),
                    ("GET", "/api/user/settings"),
                    ("PATCH", "/api/user/settings"),
                    ("POST", "/api/user/password"),
                    ("POST", "/api/user/account/delete"),
                    ("GET", "/api/store/cart"),
                    ("POST", "/api/store/cart"),
                    ("PATCH", "/api/store/cart/00000000-0000-4000-8000-000000000001"),
                    ("DELETE", "/api/store/cart/00000000-0000-4000-8000-000000000001"),
                    ("GET", "/api/store/wishlist"),
                    ("POST", "/api/store/wishlist"),
                    ("DELETE", "/api/store/wishlist/00000000-0000-4000-8000-000000000001"),
                    ("GET", "/api/store/orders/my"),
                    ("POST", "/api/store/checkout"),
                )
                for method, path in c2a_cases:
                    r_bad = await client.request(method, path, headers=headers)
                    assert r_bad.status_code == 401, f"{method} {path} expected 401 for bad uid"
                    assert r_bad.json() == {"error": "Unauthorized"}
                    r_invalid = await client.request(
                        method,
                        path,
                        headers={"Authorization": "Bearer invalid-token"},
                    )
                    assert r_invalid.status_code == 401, f"{method} {path} expected 401 for invalid token"
                    assert r_invalid.json() == {"error": "Unauthorized"}
                    r_missing = await client.request(method, path)
                    assert r_missing.status_code == 401, f"{method} {path} expected 401 for missing token"
                    assert r_missing.json() == {"error": "Missing Bearer token"}

                opt_resp = await client.get(f"/api/challenges/{challenge_id}", headers=headers)
                assert opt_resp.status_code == 200
                assert "participations" not in opt_resp.json()

            active_tok = sign_jwt(str(active_uid), role="MEMBER", secret=secret)
            ok_req = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {active_tok}"})
            assert ok_req.status_code == 200
            ok_opt = await client.get(
                f"/api/challenges/{challenge_id}",
                headers={"Authorization": f"Bearer {active_tok}"},
            )
            assert ok_opt.status_code == 200
            assert "participations" in ok_opt.json()
    finally:
        from app.models.user import Workspace

        async with factory() as cleanup:
            await cleanup.execute(delete(Challenge).where(Challenge.id == challenge_id))
            await cleanup.execute(delete(CommunityGroup).where(CommunityGroup.id == group_id))
            await cleanup.execute(delete(Workspace).where(Workspace.owner_id.in_([active_uid, deactivated_uid])))
            await cleanup.execute(delete(User).where(User.id.in_([active_uid, deactivated_uid])))
            await cleanup.commit()
        await dispose_engine()
        get_settings.cache_clear()
