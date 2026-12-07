from __future__ import annotations

import os
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.main import create_app
from app.models.challenge import Challenge, ChallengeParticipation, CommunityGroup
from app.models.user import User, Workspace, WorkspaceMember

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase3-platform-onboarding-secret-012345"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def platform_db_env() -> AsyncIterator[None]:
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


def _make_app(*, allow_anon_onboarding: bool = False) -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            ALLOW_DEV_AUTH=False,
            ALLOW_ANON_ONBOARDING=allow_anon_onboarding,
        )
    )


async def _cleanup_onboarding_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    factory = get_session_factory()
    async with factory() as session:
        challenge_ids = list(
            (await session.scalars(select(Challenge.id).where(Challenge.creator_id.in_(user_ids)))).all()
        )
        group_ids = list(
            (await session.scalars(select(CommunityGroup.id).where(CommunityGroup.owner_id.in_(user_ids)))).all()
        )
        await session.execute(
            delete(ChallengeParticipation).where(ChallengeParticipation.user_id.in_(user_ids))
        )
        if challenge_ids:
            await session.execute(
                delete(ChallengeParticipation).where(ChallengeParticipation.challenge_id.in_(challenge_ids))
            )
            await session.execute(delete(Challenge).where(Challenge.id.in_(challenge_ids)))
        if group_ids:
            await session.execute(delete(Challenge).where(Challenge.group_id.in_(group_ids)))
            await session.execute(delete(CommunityGroup).where(CommunityGroup.id.in_(group_ids)))
        await session.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(user_ids)))
        await session.execute(delete(Workspace).where(Workspace.owner_id.in_(user_ids)))
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping platform context DB tests")
async def test_platform_context_returns_identity_workspace_and_modules(platform_db_env: None) -> None:
    del platform_db_env
    tag = uuid.uuid4().hex[:8]
    email = f"ctx_{tag}@example.test"
    created_ids: list[uuid.UUID] = []
    app = _make_app()

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            unauth = await client.get("/api/platform/context")
            assert unauth.status_code == 401
            assert unauth.json() == {"error": "Missing Bearer token"}

            missing_tok = sign_jwt(str(uuid.uuid4()), email="ghost@example.test", secret=TEST_JWT_SECRET)
            not_found = await client.get("/api/platform/context", headers={"Authorization": f"Bearer {missing_tok}"})
            assert not_found.status_code == 404
            assert not_found.json() == {"error": "User not found"}

            reg = await client.post(
                "/api/auth/register",
                json={"email": email, "password": "Password123!", "name": "Context User"},
            )
            assert reg.status_code == 201
            reg_body = reg.json()
            created_ids.append(uuid.UUID(reg_body["user"]["id"]))

            ctx = await client.get(
                "/api/platform/context",
                headers={"Authorization": f"Bearer {reg_body['token']}"},
            )
            assert ctx.status_code == 200
            ctx_body = ctx.json()
            assert ctx_body["userIdentity"] == {
                "id": reg_body["user"]["id"],
                "email": email,
                "displayName": "Context User",
                "onboardingCompleted": True,
            }
            assert ctx_body["workspace"]["name"] == "Context User's Personal Space"
            assert ctx_body["workspace"]["role"] == "MEMBER"
            assert ctx_body["enabledModules"] == [
                "HOME",
                "COACHING",
                "WORKOUTS",
                "NUTRITION",
                "REPORTS",
                "COMMUNITY",
                "STORE",
                "SETTINGS",
            ]
    finally:
        await _cleanup_onboarding_users(created_ids)


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping onboarding DB tests")
async def test_f6_onboarding_auth_gate_and_allow_anon_flag(platform_db_env: None) -> None:
    del platform_db_env
    created_ids: list[uuid.UUID] = []
    default_app = _make_app(allow_anon_onboarding=False)

    payload = {
        "primaryGoal": "General consistency",
        "experienceLevel": "intermediate",
        "dietaryPreferences": [],
        "timeAvailability": "45 min",
    }

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=default_app), base_url="http://testserver") as c:
        no_tok = await c.post("/api/onboarding", json=payload)
        assert no_tok.status_code == 401
        assert no_tok.json() == {"error": "Missing Bearer token"}

        bad_tok = await c.post("/api/onboarding", json=payload, headers={"Authorization": "Bearer bad.token.here"})
        assert bad_tok.status_code == 401
        assert bad_tok.json() == {"error": "Unauthorized"}

    anon_app = _make_app(allow_anon_onboarding=True)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=anon_app), base_url="http://testserver") as c:
            ok_anon = await c.post("/api/onboarding", json=payload)
            assert ok_anon.status_code == 200
            body = ok_anon.json()
            created_ids.append(uuid.UUID(body["id"]))
            assert body["email"].endswith("@pending.local")
            assert body["onboardingCompleted"] is True
            assert body["participation"]["challenge"]["group"]["name"] == "Consistency Club"
    finally:
        await _cleanup_onboarding_users(created_ids)


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping onboarding branches DB test")
@pytest.mark.parametrize(
    ("primary_goal", "experience_level", "dietary_preferences", "time_availability", "expected_group"),
    [
        ("Build strength", "intermediate", [], "45 min", "Strength Builders"),
        ("Lose fat", "intermediate", [], "45 min", "Fat Loss Circle"),
        ("Stay active", "intermediate", ["plant-based"], "45 min", "Plant Powered Crew"),
        ("Stay active", "beginner", [], "45 min", "Foundations Crew"),
        ("Stay active", "intermediate", [], "25 min", "Busy Momentum"),
        ("Stay active", "intermediate", [], "60 min", "Consistency Club"),
    ],
)
async def test_onboarding_all_keyword_branches_30_day_challenge_and_upsert(
    platform_db_env: None,
    primary_goal: str,
    experience_level: str,
    dietary_preferences: list[str],
    time_availability: str,
    expected_group: str,
) -> None:
    del platform_db_env
    tag = uuid.uuid4().hex[:8]
    email = f"onb_{tag}@example.test"
    created_ids: list[uuid.UUID] = []
    app = _make_app()

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            reg = await client.post("/api/auth/register", json={"email": email, "password": "Password123!"})
            assert reg.status_code == 201
            token = reg.json()["token"]
            uid = uuid.UUID(reg.json()["user"]["id"])
            created_ids.append(uid)

            bad = await client.post(
                "/api/onboarding",
                json={"primaryGoal": "", "experienceLevel": "new", "dietaryPreferences": [], "timeAvailability": "20m"},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert bad.status_code == 400
            assert bad.json() == {
                "error": "primaryGoal, experienceLevel, dietaryPreferences[], and timeAvailability are required"
            }

            req_json = {
                "primaryGoal": primary_goal,
                "experienceLevel": experience_level,
                "dietaryPreferences": dietary_preferences,
                "timeAvailability": time_availability,
            }
            first = await client.post(
                "/api/onboarding",
                json=req_json,
                headers={"Authorization": f"Bearer {token}"},
            )
            assert first.status_code == 200
            body = first.json()
            assert body["participation"]["challenge"]["group"]["name"] == expected_group
            assert body["participation"]["status"] == "JOINED"
            assert body["assignedCommunityGroupId"] == body["participation"]["challenge"]["group"]["id"]
            assert body["assignedChallengeId"] == body["participation"]["challenge"]["id"]
            assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$", body["createdAt"])

            starts_str = body["participation"]["challenge"]["startsAt"]
            ends_str = body["participation"]["challenge"]["endsAt"]
            starts_dt = datetime.fromisoformat(starts_str)
            ends_dt = datetime.fromisoformat(ends_str)
            assert starts_dt.astimezone(UTC).hour == 0
            assert starts_dt.astimezone(UTC).minute == 0
            assert starts_dt.astimezone(UTC).second == 0
            assert ends_dt - starts_dt == timedelta(days=30)

            # Second submission upserts the same ChallengeParticipation row cleanly
            second = await client.post(
                "/api/onboarding",
                json=req_json,
                headers={"Authorization": f"Bearer {token}"},
            )
            assert second.status_code == 200
            assert second.json()["participation"]["id"] == body["participation"]["id"]

        factory = get_session_factory()
        async with factory() as session:
            part_count = await session.scalar(
                select(func.count()).select_from(ChallengeParticipation).where(ChallengeParticipation.user_id == uid)
            )
            assert part_count == 1
    finally:
        await _cleanup_onboarding_users(created_ids)
