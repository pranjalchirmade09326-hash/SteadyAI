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
from sqlalchemy import delete, select

from app.core import timeutil
from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.core.timeutil import utc_day_start, utc_now
from app.main import create_app
from app.models.challenge import Challenge, ChallengeCheckIn, ChallengeParticipation, CommunityGroup
from app.models.enums import (
    ChallengeStatus,
    CoachAssignmentStatus,
    CoachFeedbackStatus,
    DailyParticipationStatus,
    HealthConnectionStatus,
    HealthProvider,
    HealthRecordType,
    NotificationType,
    ParticipationStatus,
    UserRole,
)
from app.models.health import HealthRecord, UserHealthConnection
from app.models.notification import NotificationDispatchLog
from app.models.nutrition import UserNutritionGoal
from app.models.store import CoachFeedbackRequest, Product, Purchase
from app.models.user import CoachAssignment, User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase5-coach-test-secret-0123456789"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def coach_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_env = {k: os.environ.get(k) for k in ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "ALLOW_DEV_AUTH")}
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    os.environ["ALLOW_DEV_AUTH"] = "false"
    get_settings.cache_clear()
    await dispose_engine()
    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in old_env.items():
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


async def _cleanup_coach_fixture_rows(
    user_ids: list[uuid.UUID],
    group_ids: list[uuid.UUID],
    product_ids: list[uuid.UUID],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        if user_ids:
            await session.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(user_ids)))
            await session.execute(delete(HealthRecord).where(HealthRecord.user_id.in_(user_ids)))
            await session.execute(delete(UserHealthConnection).where(UserHealthConnection.user_id.in_(user_ids)))
            await session.execute(delete(UserNutritionGoal).where(UserNutritionGoal.user_id.in_(user_ids)))
            await session.execute(delete(CoachFeedbackRequest).where(CoachFeedbackRequest.user_id.in_(user_ids)))
            await session.execute(delete(Purchase).where(Purchase.buyer_id.in_(user_ids)))
            await session.execute(
                delete(CoachAssignment).where(
                    CoachAssignment.coach_id.in_(user_ids) | CoachAssignment.member_id.in_(user_ids)
                )
            )
            await session.execute(
                delete(ChallengeParticipation).where(ChallengeParticipation.user_id.in_(user_ids))
            )
        if group_ids:
            await session.execute(delete(Challenge).where(Challenge.group_id.in_(group_ids)))
            await session.execute(delete(CommunityGroup).where(CommunityGroup.id.in_(group_ids)))
        if product_ids:
            await session.execute(delete(Product).where(Product.id.in_(product_ids)))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping coach DB tests")
async def test_coach_roster_and_review_queues_and_rbac(coach_db_env: None) -> None:
    del coach_db_env
    tag = uuid.uuid4().hex[:8]
    coach_id = uuid.uuid4()
    member_active_id = uuid.uuid4()
    member_risk_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    group_id = uuid.uuid4()
    challenge_id = uuid.uuid4()
    product_id = uuid.uuid4()
    now = utc_now()
    today = utc_day_start(now)

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=coach_id,
                    email=f"coach-{tag}@example.com",
                    username=f"coach_{tag}",
                    display_name="Coach Alpha",
                    role=UserRole.COACH,
                ),
                User(
                    id=member_active_id,
                    email=f"m1-{tag}@example.com",
                    username=f"m1_{tag}",
                    display_name="Alice Wonder",
                    role=UserRole.MEMBER,
                    primary_goal="Build strength",
                ),
                User(
                    id=member_risk_id,
                    email=f"m2-{tag}@example.com",
                    username=f"m2_{tag}",
                    display_name="Bob Risk",
                    role=UserRole.MEMBER,
                    primary_goal="Consistency",
                ),
                User(
                    id=admin_id,
                    email=f"admin-{tag}@example.com",
                    username=f"admin_{tag}",
                    display_name="Admin User",
                    role=UserRole.ADMIN,
                ),
                CommunityGroup(id=group_id, name=f"Group {tag}", owner_id=coach_id),
                Challenge(
                    id=challenge_id,
                    group_id=group_id,
                    creator_id=coach_id,
                    title="30-Day Consistency",
                    status=ChallengeStatus.ACTIVE,
                ),
                Product(
                    id=product_id,
                    creator_id=coach_id,
                    name="Coach Check-in Pack",
                    price_cents=1500,
                    is_active=True,
                ),
            ]
        )
        await session.flush()

        p1 = ChallengeParticipation(
            id=uuid.uuid4(),
            challenge_id=challenge_id,
            user_id=member_active_id,
            status=ParticipationStatus.JOINED,
        )
        p2 = ChallengeParticipation(
            id=uuid.uuid4(),
            challenge_id=challenge_id,
            user_id=member_risk_id,
            status=ParticipationStatus.JOINED,
        )
        session.add_all([p1, p2])
        await session.flush()

        session.add_all(
            [
                CoachAssignment(
                    id=uuid.uuid4(),
                    coach_id=coach_id,
                    member_id=member_active_id,
                    status=CoachAssignmentStatus.ACTIVE,
                    assigned_at=now - timedelta(days=3),
                ),
                CoachAssignment(
                    id=uuid.uuid4(),
                    coach_id=coach_id,
                    member_id=member_risk_id,
                    status=CoachAssignmentStatus.ACTIVE,
                    assigned_at=now - timedelta(days=2),
                ),
                ChallengeCheckIn(
                    id=uuid.uuid4(),
                    challenge_id=challenge_id,
                    participation_id=p1.id,
                    check_in_date=today,
                    participation_status=DailyParticipationStatus.COMPLETED,
                ),
                ChallengeCheckIn(
                    id=uuid.uuid4(),
                    challenge_id=challenge_id,
                    participation_id=p2.id,
                    check_in_date=today - timedelta(days=5),
                    participation_status=DailyParticipationStatus.SKIPPED,
                ),
                CoachFeedbackRequest(
                    id=uuid.uuid4(),
                    user_id=member_active_id,
                    product_id=product_id,
                    topic="Squat form check",
                    context="Lower back rounding",
                    preferred_outcome="Cueing adjustments",
                    status=CoachFeedbackStatus.REQUESTED,
                ),
            ]
        )
        await session.commit()

    try:
        app = _make_app()
        member_tok = sign_jwt(str(member_active_id), role="MEMBER", secret=TEST_JWT_SECRET)
        coach_tok = sign_jwt(str(coach_id), role="COACH", secret=TEST_JWT_SECRET)
        admin_tok = sign_jwt(str(admin_id), role="ADMIN", secret=TEST_JWT_SECRET)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            for path in ("/api/coach/roster", "/api/coach/review-queue", "/api/coach/feedback-queue"):
                forbidden = await client.get(path, headers={"Authorization": f"Bearer {member_tok}"})
                assert forbidden.status_code == 403

            roster_resp = await client.get("/api/coach/roster", headers={"Authorization": f"Bearer {coach_tok}"})
            assert roster_resp.status_code == 200
            roster_data = roster_resp.json()
            assert roster_data["totalAssigned"] == 2
            assert roster_data["members"][0]["currentStreak"] == 1
            assert roster_data["members"][0]["pendingFeedbackCount"] == 1
            assert roster_data["members"][1]["adherenceRate"] == 0

            admin_resp = await client.get("/api/coach/roster", headers={"Authorization": f"Bearer {admin_tok}"})
            assert admin_resp.status_code == 200
            assert admin_resp.json()["totalAssigned"] == 0

            queue_resp = await client.get("/api/coach/review-queue", headers={"Authorization": f"Bearer {coach_tok}"})
            alias_resp = await client.get(
                "/api/coach/feedback-queue", headers={"Authorization": f"Bearer {coach_tok}"}
            )
            assert queue_resp.status_code == 200
            assert alias_resp.json() == queue_resp.json()
            queue = queue_resp.json()["queue"]
            assert len(queue) == 2
            assert queue[0]["category"] == "FORM_CHECK"
            assert queue[0]["avatarInitials"] == "AW"
            assert queue[1]["id"] == f"inactivity-risk-{member_risk_id}"
            assert queue[1]["category"] == "MISSED_LOGS"
    finally:
        await _cleanup_coach_fixture_rows(
            [coach_id, member_active_id, member_risk_id, admin_id],
            [group_id],
            [product_id],
        )


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping coach DB tests")
async def test_coach_feedback_submission_transactions_and_clamping(coach_db_env: None) -> None:
    del coach_db_env
    tag = uuid.uuid4().hex[:8]
    coach_id = uuid.uuid4()
    other_coach_id = uuid.uuid4()
    member_id = uuid.uuid4()
    product_id = uuid.uuid4()
    req_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=coach_id,
                    email=f"c1-{tag}@example.com",
                    username=f"c1_{tag}",
                    display_name="Coach One",
                    role=UserRole.COACH,
                ),
                User(
                    id=other_coach_id,
                    email=f"c2-{tag}@example.com",
                    username=f"c2_{tag}",
                    display_name="Coach Two",
                    role=UserRole.COACH,
                ),
                User(
                    id=member_id,
                    email=f"m-{tag}@example.com",
                    username=f"m_{tag}",
                    display_name="Member Target",
                    role=UserRole.MEMBER,
                ),
                Product(
                    id=product_id,
                    creator_id=coach_id,
                    name="Macro Coach Check",
                    price_cents=1200,
                    is_active=True,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                CoachAssignment(
                    id=uuid.uuid4(),
                    coach_id=coach_id,
                    member_id=member_id,
                    status=CoachAssignmentStatus.ACTIVE,
                ),
                UserNutritionGoal(id=uuid.uuid4(), user_id=member_id, daily_calorie_target=1200),
                CoachFeedbackRequest(
                    id=req_id,
                    user_id=member_id,
                    product_id=product_id,
                    topic="Calorie check",
                    status=CoachFeedbackStatus.REQUESTED,
                ),
            ]
        )
        await session.commit()

    try:
        app = _make_app()
        coach_tok = sign_jwt(str(coach_id), role="COACH", secret=TEST_JWT_SECRET)
        other_coach_tok = sign_jwt(str(other_coach_id), role="COACH", secret=TEST_JWT_SECRET)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            bad_missing = await client.post(
                "/api/coach/feedback",
                json={"reply": "Good work"},
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert bad_missing.status_code == 400

            bad_empty_reply = await client.post(
                "/api/coach/feedback",
                json={"feedbackRequestId": str(req_id), "reply": "   "},
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert bad_empty_reply.status_code == 400

            forbidden_coach = await client.post(
                "/api/coach/feedback",
                json={"feedbackRequestId": str(req_id), "reply": "Unauthorized"},
                headers={"Authorization": f"Bearer {other_coach_tok}"},
            )
            assert forbidden_coach.status_code == 403

            ok_req = await client.post(
                "/api/coach/feedback",
                json={
                    "feedbackRequestId": str(req_id),
                    "reply": "Keep protein high",
                    "calorieAdjustmentKcal": -500,
                },
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert ok_req.status_code == 200
            body = ok_req.json()
            assert body["success"] is True
            assert body["notificationDispatched"] is True
            assert body["updatedRequest"]["status"] == "RESPONDED"
            assert body["updatedRequest"]["coachReply"] == "Keep protein high"

            ok_inactivity = await client.post(
                "/api/coach/feedback",
                json={
                    "feedbackRequestId": f"inactivity-risk-{member_id}",
                    "feedbackText": "Checking in on your streak!",
                    "calorieAdjustmentKcal": 9000,
                },
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert ok_inactivity.status_code == 200
            assert "updatedRequest" not in ok_inactivity.json()

            ok_float_cal = await client.post(
                "/api/coach/feedback",
                json={
                    "memberId": str(member_id),
                    "feedbackText": "Adjusting calories smoothly.",
                    "category": "Weekly Check-in",
                    "calorieAdjustmentKcal": -250.5,
                },
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert ok_float_cal.status_code == 200
            assert "updatedRequest" not in ok_float_cal.json()

        async with factory() as verify_session:
            goal = await verify_session.scalar(
                select(UserNutritionGoal).where(UserNutritionGoal.user_id == member_id)
            )
            assert goal is not None
            # 1200 - 500 = 1000 (clamped) -> +9000 = 6000 (clamped) -> round(6000 - 250.5) = 5750
            assert goal.daily_calorie_target == 5750

            logs = (
                await verify_session.scalars(
                    select(NotificationDispatchLog).where(
                        NotificationDispatchLog.user_id == member_id,
                        NotificationDispatchLog.type == NotificationType.COACH_FEEDBACK,
                    )
                )
            ).all()
            assert len(logs) == 3
            assert any(
                isinstance(log.payload, dict) and log.payload.get("category") == "Weekly Check-in"
                for log in logs
            )
    finally:
        await _cleanup_coach_fixture_rows([coach_id, other_coach_id, member_id], [], [product_id])


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping coach DB tests")
async def test_coach_metrics_and_member_reports_guards_and_bounds(coach_db_env: None) -> None:
    del coach_db_env
    tag = uuid.uuid4().hex[:8]
    coach_id = uuid.uuid4()
    other_coach_id = uuid.uuid4()
    member_id = uuid.uuid4()
    admin_id = uuid.uuid4()
    conn_id = uuid.uuid4()
    now = utc_now()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=coach_id,
                    email=f"mc-{tag}@example.com",
                    username=f"mc_{tag}",
                    display_name="Metrics Coach",
                    role=UserRole.COACH,
                ),
                User(
                    id=other_coach_id,
                    email=f"oc-{tag}@example.com",
                    username=f"oc_{tag}",
                    display_name="Other Coach",
                    role=UserRole.COACH,
                ),
                User(
                    id=member_id,
                    email=f"mm-{tag}@example.com",
                    username=f"mm_{tag}",
                    display_name="Metrics Member",
                    role=UserRole.MEMBER,
                    primary_goal="Mobility",
                ),
                User(
                    id=admin_id,
                    email=f"ma-{tag}@example.com",
                    username=f"ma_{tag}",
                    display_name="Metrics Admin",
                    role=UserRole.ADMIN,
                ),
            ]
        )
        await session.flush()
        session.add(
            CoachAssignment(
                id=uuid.uuid4(),
                coach_id=coach_id,
                member_id=member_id,
                status=CoachAssignmentStatus.ACTIVE,
                assigned_at=now - timedelta(days=2),
            )
        )
        session.add(
            UserHealthConnection(
                id=conn_id,
                user_id=member_id,
                provider=HealthProvider.HEALTH_CONNECT,
                status=HealthConnectionStatus.ACTIVE,
                device_install_id=f"dev-{tag}",
            )
        )
        await session.flush()
        session.add_all(
            [
                HealthRecord(
                    id=uuid.uuid4(),
                    user_id=member_id,
                    connection_id=conn_id,
                    external_record_id=f"recent-w-{tag}",
                    type=HealthRecordType.WORKOUT,
                    start_time=now - timedelta(days=3),
                    value=42,
                    unit="minutes",
                ),
                HealthRecord(
                    id=uuid.uuid4(),
                    user_id=member_id,
                    connection_id=conn_id,
                    external_record_id=f"recent-s-{tag}",
                    type=HealthRecordType.STEPS,
                    start_time=now - timedelta(days=1),
                    value=7500,
                    unit="steps",
                ),
                HealthRecord(
                    id=uuid.uuid4(),
                    user_id=member_id,
                    connection_id=conn_id,
                    external_record_id=f"old-w-{tag}",
                    type=HealthRecordType.WORKOUT,
                    start_time=now - timedelta(days=120),
                    value=60,
                    unit="minutes",
                ),
            ]
        )
        await session.commit()

    try:
        app = _make_app()
        coach_tok = sign_jwt(str(coach_id), role="COACH", secret=TEST_JWT_SECRET)
        other_coach_tok = sign_jwt(str(other_coach_id), role="COACH", secret=TEST_JWT_SECRET)
        admin_tok = sign_jwt(str(admin_id), role="ADMIN", secret=TEST_JWT_SECRET)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            metrics = await client.get("/api/coach/metrics", headers={"Authorization": f"Bearer {coach_tok}"})
            assert metrics.status_code == 200
            mbody = metrics.json()
            assert mbody["totalClients"] == 1
            assert mbody["newClientsThisWeek"] == 1
            assert mbody["adherenceRate"] == 1

            forbidden = await client.get(
                f"/api/coach/members/{member_id}/reports",
                headers={"Authorization": f"Bearer {other_coach_tok}"},
            )
            assert forbidden.status_code == 403

            default_rep = await client.get(
                f"/api/coach/members/{member_id}/reports",
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert default_rep.status_code == 200
            drep = default_rep.json()
            # Default 90-day cutoff excludes the 120-day old record
            assert len(drep["healthRecords"]) == 2
            assert "createdAt" in drep["healthRecords"][0]
            assert "updatedAt" in drep["healthRecords"][0]
            assert drep["workoutHistory"][0]["durationMinutes"] == 42

            bounded_rep = await client.get(
                f"/api/coach/members/{member_id}/reports",
                params={"from": (now - timedelta(days=150)).date().isoformat(), "limit": 1},
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            assert bounded_rep.status_code == 200
            assert len(bounded_rep.json()["healthRecords"]) == 1

            missing_member = await client.get(
                f"/api/coach/members/{uuid.uuid4()}/reports",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            assert missing_member.status_code == 404
    finally:
        await _cleanup_coach_fixture_rows([coach_id, other_coach_id, member_id, admin_id], [], [])


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping coach DB tests")
async def test_coach_feedback_frozen_clock_unique_dedupe_keys(
    coach_db_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two coach feedback dispatches with a frozen clock must generate distinct dedupeKey values."""
    del coach_db_env
    tag = uuid.uuid4().hex[:8]
    coach_id = uuid.uuid4()
    member_id = uuid.uuid4()
    frozen_now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
    expected_ms = int(frozen_now.timestamp() * 1000)

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=coach_id,
                    email=f"coach_frozen_{tag}@test.local",
                    username=f"coach_frozen_{tag}",
                    role=UserRole.COACH,
                ),
                User(
                    id=member_id,
                    email=f"member_frozen_{tag}@test.local",
                    username=f"member_frozen_{tag}",
                    role=UserRole.MEMBER,
                ),
                CoachAssignment(
                    id=uuid.uuid4(),
                    coach_id=coach_id,
                    member_id=member_id,
                    status=CoachAssignmentStatus.ACTIVE,
                ),
            ]
        )
        await session.commit()

    monkeypatch.setattr(timeutil, "utc_now", lambda: frozen_now)
    app = _make_app()
    coach_tok = sign_jwt(str(coach_id), role="COACH", secret=TEST_JWT_SECRET)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            first = await client.post(
                "/api/coach/feedback",
                json={"memberId": str(member_id), "feedbackText": "First check-in note"},
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            second = await client.post(
                "/api/coach/feedback",
                json={"memberId": str(member_id), "feedbackText": "Second check-in note"},
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert first.status_code == 200
            assert second.status_code == 200

        async with factory() as verify_session:
            logs = (
                await verify_session.scalars(
                    select(NotificationDispatchLog).where(
                        NotificationDispatchLog.user_id == member_id,
                        NotificationDispatchLog.type == NotificationType.COACH_FEEDBACK,
                    )
                )
            ).all()
            assert len(logs) == 2
            keys = [log.dedupe_key for log in logs]
            assert len(set(keys)) == 2
            pattern = re.compile(rf"^coach-feedback-{coach_id}-{member_id}-{expected_ms}-[0-9a-f]{{8}}$")
            for key in keys:
                assert pattern.match(key), f"Unexpected dedupeKey format: {key}"
    finally:
        await _cleanup_coach_fixture_rows([coach_id, member_id], [], [])
