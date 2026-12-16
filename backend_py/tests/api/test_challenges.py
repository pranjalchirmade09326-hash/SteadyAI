from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.main import create_app
from app.models.challenge import (
    Challenge,
    ChallengeCheckIn,
    ChallengeParticipation,
    CommunityGroup,
)
from app.models.enums import ChallengeStatus, ParticipationStatus, UserRole
from app.models.user import User
from app.services.challenges import utc_day_start

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase4-challenges-secret-01234567890123"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def challenges_db_env() -> AsyncIterator[None]:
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


def _make_app() -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            ALLOW_DEV_AUTH=False,
        )
    )


async def _cleanup(
    *,
    user_ids: list[uuid.UUID],
    group_ids: list[uuid.UUID],
    challenge_ids: list[uuid.UUID],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        if challenge_ids:
            await session.execute(delete(ChallengeCheckIn).where(ChallengeCheckIn.challenge_id.in_(challenge_ids)))
            await session.execute(
                delete(ChallengeParticipation).where(ChallengeParticipation.challenge_id.in_(challenge_ids))
            )
            await session.execute(delete(Challenge).where(Challenge.id.in_(challenge_ids)))
        if group_ids:
            await session.execute(delete(CommunityGroup).where(CommunityGroup.id.in_(group_ids)))
        if user_ids:
            await session.execute(delete(ChallengeParticipation).where(ChallengeParticipation.user_id.in_(user_ids)))
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping challenges DB tests")
async def test_concurrent_check_ins_only_one_succeeds(challenges_db_env: None) -> None:
    del challenges_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    group_id = uuid.uuid4()
    challenge_id = uuid.uuid4()
    participation_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add(
            User(
                id=user_id,
                email=f"chal-{tag}@example.com",
                username=f"chal_{tag}",
                display_name="Challenge Racer",
            )
        )
        await session.flush()
        session.add(
            CommunityGroup(
                id=group_id,
                name=f"Concurrent Group {tag}",
                owner_id=user_id,
            )
        )
        await session.flush()
        starts = utc_day_start()
        session.add(
            Challenge(
                id=challenge_id,
                group_id=group_id,
                creator_id=user_id,
                title=f"Concurrent Challenge {tag}",
                starts_at=starts,
                status=ChallengeStatus.ACTIVE,
            )
        )
        await session.flush()
        session.add(
            ChallengeParticipation(
                id=participation_id,
                challenge_id=challenge_id,
                user_id=user_id,
                status=ParticipationStatus.JOINED,
            )
        )
        await session.commit()

    token = sign_jwt(
        str(user_id),
        email=f"chal-{tag}@example.com",
        role=UserRole.MEMBER.value,
        secret=TEST_JWT_SECRET,
    )
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            r1, r2 = await asyncio.gather(
                client.post(
                    "/api/challenges/check-in",
                    json={"status": "COMPLETED"},
                    headers={"Authorization": f"Bearer {token}"},
                ),
                client.post(
                    "/api/challenges/check-in",
                    json={"status": "COMPLETED"},
                    headers={"Authorization": f"Bearer {token}"},
                ),
            )
        assert sorted([r1.status_code, r2.status_code]) == [201, 409]
        conflict_resp = r1 if r1.status_code == 409 else r2
        assert conflict_resp.json() == {"error": "Check-in already submitted for today"}

        async with factory() as session:
            rows = list(
                (
                    await session.scalars(
                        select(ChallengeCheckIn).where(ChallengeCheckIn.participation_id == participation_id)
                    )
                ).all()
            )
            assert len(rows) == 1
    finally:
        await _cleanup(user_ids=[user_id], group_ids=[group_id], challenge_ids=[challenge_id])


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping challenges DB tests")
async def test_enroll_ignores_spoofed_user_id_and_creates_default_challenge(challenges_db_env: None) -> None:
    del challenges_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        pre_active_id = await session.scalar(
            select(Challenge.id).where(Challenge.status == ChallengeStatus.ACTIVE).limit(1)
        )
        session.add_all(
            [
                User(id=user_id, email=f"e1-{tag}@example.com", username=f"e1_{tag}", display_name="Enrollee"),
                User(id=other_user_id, email=f"e2-{tag}@example.com", username=f"e2_{tag}", display_name="Other"),
            ]
        )
        await session.commit()

    token = sign_jwt(
        str(user_id),
        email=f"e1-{tag}@example.com",
        role=UserRole.MEMBER.value,
        secret=TEST_JWT_SECRET,
    )
    app = _make_app()
    created_challenge_ids: list[uuid.UUID] = []
    created_group_ids: list[uuid.UUID] = []
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/challenges/enroll",
                json={"userId": str(other_user_id)},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 201
            data = resp.json()
            assert data["userId"] == str(user_id)
            assert data["enrolled"] is True
            assert data["participation"]["status"] == "JOINED"
            if pre_active_id is None:
                created_challenge_ids.append(uuid.UUID(data["challengeId"]))
                created_group_ids.append(uuid.UUID(data["groupId"]))
    finally:
        await _cleanup(
            user_ids=[user_id, other_user_id],
            group_ids=created_group_ids,
            challenge_ids=created_challenge_ids,
        )
