from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.core.timeutil import utc_now
from app.main import create_app
from app.models.challenge import Challenge, ChallengeParticipation, CommunityGroup
from app.models.community import Post, Reaction
from app.models.enums import ChallengeStatus, ParticipationStatus, PostType, ReactionType, UserRole
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase4-community-secret-01234567890123"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def community_db_env() -> AsyncIterator[None]:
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
    post_ids: list[uuid.UUID],
    challenge_ids: list[uuid.UUID],
    group_ids: list[uuid.UUID],
    user_ids: list[uuid.UUID],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        if post_ids:
            await session.execute(delete(Reaction).where(Reaction.post_id.in_(post_ids)))
            await session.execute(delete(Post).where(Post.id.in_(post_ids)))
        if group_ids:
            await session.execute(delete(Post).where(Post.group_id.in_(group_ids)))
        if challenge_ids:
            await session.execute(
                delete(ChallengeParticipation).where(ChallengeParticipation.challenge_id.in_(challenge_ids))
            )
            await session.execute(delete(Challenge).where(Challenge.id.in_(challenge_ids)))
        if group_ids:
            await session.execute(delete(CommunityGroup).where(CommunityGroup.id.in_(group_ids)))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping community DB tests")
async def test_feed_cursor_keeps_challenge_scope_and_ignores_other_challenges(community_db_env: None) -> None:
    del community_db_env
    tag = uuid.uuid4().hex[:8]
    u1_id = uuid.uuid4()
    u2_id = uuid.uuid4()
    g1_id = uuid.uuid4()
    c1_id = uuid.uuid4()
    c2_id = uuid.uuid4()
    now = utc_now().replace(microsecond=0)

    p_active_new = uuid.uuid4()
    p_other_chal = uuid.uuid4()
    p_group_null = uuid.uuid4()
    p_active_old = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=u1_id, email=f"cm1-{tag}@example.com", username=f"cm1_{tag}", display_name="Member One"),
                User(id=u2_id, email=f"cm2-{tag}@example.com", username=f"cm2_{tag}", display_name="Member Two"),
            ]
        )
        await session.flush()
        session.add(CommunityGroup(id=g1_id, name=f"Group {tag}", owner_id=u1_id))
        await session.flush()
        session.add_all(
            [
                Challenge(id=c1_id, group_id=g1_id, creator_id=u1_id, title="Active 1", status=ChallengeStatus.ACTIVE),
                Challenge(id=c2_id, group_id=g1_id, creator_id=u2_id, title="Other 2", status=ChallengeStatus.ACTIVE),
            ]
        )
        await session.flush()
        session.add(
            ChallengeParticipation(
                id=uuid.uuid4(),
                challenge_id=c1_id,
                user_id=u1_id,
                status=ParticipationStatus.JOINED,
                created_at=now,
            )
        )
        session.add_all(
            [
                Post(
                    id=p_active_new,
                    author_id=u1_id,
                    group_id=g1_id,
                    challenge_id=c1_id,
                    type=PostType.WIN,
                    content="Post 1 active",
                    created_at=now - timedelta(minutes=1),
                ),
                Post(
                    id=p_other_chal,
                    author_id=u2_id,
                    group_id=g1_id,
                    challenge_id=c2_id,
                    type=PostType.WIN,
                    content="Post 2 DIFFERENT challenge",
                    created_at=now - timedelta(minutes=2),
                ),
                Post(
                    id=p_group_null,
                    author_id=u1_id,
                    group_id=g1_id,
                    challenge_id=None,
                    type=PostType.QUESTION,
                    content="Post 3 group level null challenge",
                    created_at=now - timedelta(minutes=3),
                ),
                Post(
                    id=p_active_old,
                    author_id=u1_id,
                    group_id=g1_id,
                    challenge_id=c1_id,
                    type=PostType.CHECK_IN,
                    content="Post 4 older active",
                    created_at=now - timedelta(minutes=4),
                ),
            ]
        )
        await session.commit()

    token = sign_jwt(str(u1_id), email=f"cm1-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.get("/api/community/feed?limit=1", headers={"Authorization": f"Bearer {token}"})
            assert r1.status_code == 200
            b1 = r1.json()
            assert [item["id"] for item in b1["items"]] == [str(p_active_new)]
            cursor = b1["nextCursor"]
            assert cursor is not None

            r2 = await client.get(
                f"/api/community/feed?limit=5&cursorCreatedAt={cursor['createdAt']}&cursorId={cursor['id']}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r2.status_code == 200
            b2 = r2.json()
            returned_ids = [item["id"] for item in b2["items"]]
            assert str(p_other_chal) not in returned_ids
            assert returned_ids == [str(p_group_null), str(p_active_old)]
    finally:
        await _cleanup(
            post_ids=[p_active_new, p_other_chal, p_group_null, p_active_old],
            challenge_ids=[c1_id, c2_id],
            group_ids=[g1_id],
            user_ids=[u1_id, u2_id],
        )


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping community DB tests")
async def test_delete_reaction_ownership_same_group_and_404(community_db_env: None) -> None:
    del community_db_env
    tag = uuid.uuid4().hex[:8]
    u1_id = uuid.uuid4()
    u2_id = uuid.uuid4()
    g1_id = uuid.uuid4()
    g2_id = uuid.uuid4()
    c1_id = uuid.uuid4()
    c2_id = uuid.uuid4()
    p1_id = uuid.uuid4()
    p2_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=u1_id, email=f"dr1-{tag}@example.com", username=f"dr1_{tag}", display_name="User One"),
                User(id=u2_id, email=f"dr2-{tag}@example.com", username=f"dr2_{tag}", display_name="User Two"),
            ]
        )
        await session.flush()
        session.add_all(
            [
                CommunityGroup(id=g1_id, name=f"Group A {tag}", owner_id=u1_id),
                CommunityGroup(id=g2_id, name=f"Group B {tag}", owner_id=u2_id),
            ]
        )
        await session.flush()
        session.add_all(
            [
                Challenge(id=c1_id, group_id=g1_id, creator_id=u1_id, title="Chal A", status=ChallengeStatus.ACTIVE),
                Challenge(id=c2_id, group_id=g2_id, creator_id=u2_id, title="Chal B", status=ChallengeStatus.ACTIVE),
            ]
        )
        await session.flush()
        session.add_all(
            [
                ChallengeParticipation(id=uuid.uuid4(), challenge_id=c1_id, user_id=u1_id, status=ParticipationStatus.JOINED),
                ChallengeParticipation(id=uuid.uuid4(), challenge_id=c2_id, user_id=u2_id, status=ParticipationStatus.JOINED),
                Post(id=p1_id, author_id=u1_id, group_id=g1_id, challenge_id=c1_id, type=PostType.WIN, content="My post"),
                Post(id=p2_id, author_id=u2_id, group_id=g2_id, challenge_id=c2_id, type=PostType.WIN, content="Other group post"),
            ]
        )
        await session.flush()
        session.add_all(
            [
                Reaction(id=uuid.uuid4(), post_id=p1_id, user_id=u1_id, type=ReactionType.LIKE),
                Reaction(id=uuid.uuid4(), post_id=p1_id, user_id=u2_id, type=ReactionType.SUPPORT),
            ]
        )
        await session.commit()

    token_u1 = sign_jwt(str(u1_id), email=f"dr1-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Missing post -> 404
            r404 = await client.delete(
                f"/api/community/posts/{uuid.uuid4()}/reactions",
                headers={"Authorization": f"Bearer {token_u1}"},
            )
            assert r404.status_code == 404
            assert r404.json() == {"error": "Post not found"}

            # Cross-group post -> 403
            r403 = await client.delete(
                f"/api/community/posts/{p2_id}/reactions",
                headers={"Authorization": f"Bearer {token_u1}"},
            )
            assert r403.status_code == 403
            assert r403.json() == {"error": "Cannot remove reactions from posts outside your community group"}

            # Same group -> 204, deletes only caller's reaction
            r204 = await client.delete(
                f"/api/community/posts/{p1_id}/reactions",
                headers={"Authorization": f"Bearer {token_u1}"},
            )
            assert r204.status_code == 204
            assert r204.content == b""

            # Safe when repeated
            r204_again = await client.delete(
                f"/api/community/posts/{p1_id}/reactions",
                headers={"Authorization": f"Bearer {token_u1}"},
            )
            assert r204_again.status_code == 204

        async with factory() as session:
            remaining = list((await session.scalars(select(Reaction).where(Reaction.post_id == p1_id))).all())
            assert [r.user_id for r in remaining] == [u2_id]
    finally:
        await _cleanup(
            post_ids=[p1_id, p2_id],
            challenge_ids=[c1_id, c2_id],
            group_ids=[g1_id, g2_id],
            user_ids=[u1_id, u2_id],
        )
