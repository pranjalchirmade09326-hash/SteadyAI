from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.timeutil import current_streak, day_key
from app.models.challenge import ChallengeCheckIn, ChallengeParticipation
from app.models.enums import (
    CoachAssignmentStatus,
    CoachFeedbackStatus,
    DailyParticipationStatus,
)
from app.models.store import CoachFeedbackRequest
from app.models.user import CoachAssignment, User
from app.schemas.coach import (
    CoachReviewQueueItemSchema,
    CoachReviewQueueResponse,
    CoachRosterMemberSchema,
    CoachRosterResponse,
)


def get_initials(name: str | None) -> str:
    """Return 2-letter uppercase initials matching Node getInitials()."""
    cleaned = (name or "").strip()
    if not cleaned:
        return "MB"
    parts = [part for part in cleaned.split() if part]
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def derive_review_category(topic: str | None) -> str:
    """Derive queue category from a CoachFeedbackRequest topic."""
    lowered = (topic or "").lower()
    if "form" in lowered:
        return "FORM_CHECK"
    if "missed" in lowered:
        return "MISSED_LOGS"
    return "WEEKLY_CHECKIN"


def _num_or_int(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def _compute_adherence_and_streak(
    check_ins: list[ChallengeCheckIn],
    *,
    now: datetime,
) -> tuple[int | float, int, ChallengeCheckIn | None]:
    if not check_ins:
        return 1, 0, None
    completed = [c for c in check_ins if c.participation_status == DailyParticipationStatus.COMPLETED]
    rate = _num_or_int(round(len(completed) / len(check_ins), 4))
    streak = current_streak({day_key(c.check_in_date) for c in completed}, now=now)
    return rate, streak, check_ins[0]


async def _load_assigned_members(
    session: AsyncSession,
    coach_id: uuid.UUID,
) -> list[tuple[CoachAssignment, User]]:
    rows = (
        await session.execute(
            select(CoachAssignment, User)
            .join(User, CoachAssignment.member_id == User.id)
            .where(
                CoachAssignment.coach_id == coach_id,
                CoachAssignment.status == CoachAssignmentStatus.ACTIVE,
            )
            .order_by(CoachAssignment.assigned_at.asc(), CoachAssignment.member_id.asc())
        )
    ).all()
    return [(assignment, member) for assignment, member in rows]


async def _load_member_check_ins(
    session: AsyncSession,
    member_id: uuid.UUID,
) -> list[ChallengeCheckIn]:
    return list(
        (
            await session.scalars(
                select(ChallengeCheckIn)
                .join(ChallengeParticipation, ChallengeCheckIn.participation_id == ChallengeParticipation.id)
                .where(ChallengeParticipation.user_id == member_id)
                .order_by(ChallengeCheckIn.check_in_date.desc())
            )
        ).all()
    )


async def get_coach_roster(
    session: AsyncSession,
    *,
    coach_id: uuid.UUID,
) -> CoachRosterResponse:
    """Return active assigned clients with streak, adherence rate, latest check-in, and pending feedback."""
    now = timeutil.utc_now()
    assigned = await _load_assigned_members(session, coach_id)
    if not assigned:
        return CoachRosterResponse(coach_id=str(coach_id), members=[], total_assigned=0)

    member_ids = [member.id for _, member in assigned]

    pending_counts_rows = (
        await session.execute(
            select(CoachFeedbackRequest.user_id, func.count(CoachFeedbackRequest.id))
            .where(
                CoachFeedbackRequest.user_id.in_(member_ids),
                CoachFeedbackRequest.status.in_([CoachFeedbackStatus.REQUESTED, CoachFeedbackStatus.IN_REVIEW]),
            )
            .group_by(CoachFeedbackRequest.user_id)
        )
    ).all()
    pending_counts = {uid: int(cnt) for uid, cnt in pending_counts_rows}

    members: list[CoachRosterMemberSchema] = []
    for _, member in assigned:
        check_ins = await _load_member_check_ins(session, member.id)
        adherence_rate, streak, latest_ci = _compute_adherence_and_streak(check_ins, now=now)
        display_name = member.display_name or member.username or member.email
        members.append(
            CoachRosterMemberSchema(
                id=str(member.id),
                name=display_name,
                email=member.email,
                primary_goal=member.primary_goal,
                current_streak=streak,
                adherence_rate=adherence_rate,
                last_check_in_date=latest_ci.check_in_date if latest_ci is not None else None,
                last_check_in_status=latest_ci.participation_status.value if latest_ci is not None else None,
                pending_feedback_count=pending_counts.get(member.id, 0),
            )
        )

    return CoachRosterResponse(
        coach_id=str(coach_id),
        members=members,
        total_assigned=len(members),
    )


async def get_coach_review_queue(
    session: AsyncSession,
    *,
    coach_id: uuid.UUID,
) -> CoachReviewQueueResponse:
    """Build combined pending CoachFeedbackRequest and synthetic inactivity-risk queue."""
    now = timeutil.utc_now()
    assigned = await _load_assigned_members(session, coach_id)
    if not assigned:
        return CoachReviewQueueResponse(queue=[], total=0)

    member_by_id = {member.id: member for _, member in assigned}
    member_ids = list(member_by_id.keys())

    pending_requests = list(
        (
            await session.scalars(
                select(CoachFeedbackRequest)
                .where(
                    CoachFeedbackRequest.user_id.in_(member_ids),
                    CoachFeedbackRequest.status.in_(
                        [CoachFeedbackStatus.REQUESTED, CoachFeedbackStatus.IN_REVIEW]
                    ),
                )
                .order_by(CoachFeedbackRequest.created_at.desc())
            )
        ).all()
    )

    queue: list[CoachReviewQueueItemSchema] = []
    requested_member_ids: set[uuid.UUID] = set()
    today_start = timeutil.utc_day_start(now)
    yesterday_start = today_start - timedelta(days=1)

    for req in pending_requests:
        member = member_by_id.get(req.user_id)
        if member is None:
            continue
        requested_member_ids.add(req.user_id)
        display_name = member.display_name or member.username or member.email
        status_str = "PENDING" if req.status == CoachFeedbackStatus.REQUESTED else req.status.value
        summary_text = req.context or req.topic

        queue.append(
            CoachReviewQueueItemSchema(
                id=str(req.id),
                member_id=str(member.id),
                member_name=display_name,
                avatar_initials=get_initials(display_name),
                category=derive_review_category(req.topic),
                topic=req.topic,
                context=req.context,
                preferred_outcome=req.preferred_outcome,
                summary=summary_text,
                workout_summary=req.topic,
                status=status_str,
                submitted_at=req.created_at,
                created_at=req.created_at,
            )
        )

    for _, member in assigned:
        if member.id in requested_member_ids:
            continue
        check_ins = await _load_member_check_ins(session, member.id)
        if not check_ins:
            continue
        adherence_rate, _, latest = _compute_adherence_and_streak(check_ins, now=now)
        assert latest is not None
        latest_day = timeutil.utc_day_start(latest.check_in_date)
        missed_recently = latest_day != today_start and latest_day != yesterday_start
        is_skipped = latest.participation_status == DailyParticipationStatus.SKIPPED
        if not (missed_recently or is_skipped or float(adherence_rate) < 0.7):
            continue

        display_name = member.display_name or member.username or member.email
        adherence_pct = round(float(adherence_rate) * 100)
        queue.append(
            CoachReviewQueueItemSchema(
                id=f"inactivity-risk-{member.id}",
                member_id=str(member.id),
                member_name=display_name,
                avatar_initials=get_initials(display_name),
                category="MISSED_LOGS",
                topic="Missed Recent Check-in",
                context=(
                    f"Adherence rate at {adherence_pct}%. "
                    f"Last recorded status: {latest.participation_status.value}."
                ),
                preferred_outcome="Re-engage member and adjust difficulty/protocol if needed.",
                summary=f"Inactivity Alert: {display_name} ({adherence_pct}% adherence)",
                workout_summary=f"Last active: {day_key(latest.check_in_date)}",
                status="PENDING",
                submitted_at=latest.check_in_date,
                created_at=latest.check_in_date,
            )
        )

    return CoachReviewQueueResponse(queue=queue, total=len(queue))
