from __future__ import annotations

import math
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.timeutil import utc_day_start
from app.models.base import utcnow
from app.models.challenge import (
    Challenge,
    ChallengeCheckIn,
    ChallengeParticipation,
    CommunityGroup,
)
from app.models.enums import ChallengeStatus, DailyParticipationStatus, ParticipationStatus
from app.models.user import User
from app.schemas.challenges import (
    ChallengeAuthResponse,
    ChallengeCreatorSchema,
    ChallengeGroupSchema,
    ChallengeParticipationStatusSchema,
    ChallengePublicResponse,
    CheckInCountsSchema,
    CheckInResponse,
    EnrollChallengeResponse,
    LatestCheckInSchema,
    ParticipationDetailSchema,
    WeeklyReflectionMetricsSchema,
    WeeklyReflectionRequest,
    WeeklyReflectionResponse,
)

ALLOWED_DAILY_STATUSES = frozenset(
    {
        DailyParticipationStatus.COMPLETED.value,
        DailyParticipationStatus.PARTIAL.value,
        DailyParticipationStatus.SKIPPED.value,
    }
)


def _to_challenge_response(
    challenge: Challenge,
    participations: list[ChallengeParticipationStatusSchema] | None,
) -> ChallengeAuthResponse | ChallengePublicResponse:
    group_schema = ChallengeGroupSchema(
        id=challenge.group.id,
        name=challenge.group.name,
        description=challenge.group.description,
        owner_id=challenge.group.owner_id,
        created_at=challenge.group.created_at,
        updated_at=challenge.group.updated_at,
    )
    creator_schema = ChallengeCreatorSchema(
        id=challenge.creator.id,
        username=challenge.creator.username,
        display_name=challenge.creator.display_name,
    )
    if participations is not None:
        return ChallengeAuthResponse(
            id=challenge.id,
            group_id=challenge.group_id,
            creator_id=challenge.creator_id,
            title=challenge.title,
            description=challenge.description,
            daily_task_description=challenge.daily_task_description,
            starts_at=challenge.starts_at,
            ends_at=challenge.ends_at,
            status=challenge.status,
            created_at=challenge.created_at,
            updated_at=challenge.updated_at,
            group=group_schema,
            creator=creator_schema,
            participations=participations,
        )
    return ChallengePublicResponse(
        id=challenge.id,
        group_id=challenge.group_id,
        creator_id=challenge.creator_id,
        title=challenge.title,
        description=challenge.description,
        daily_task_description=challenge.daily_task_description,
        starts_at=challenge.starts_at,
        ends_at=challenge.ends_at,
        status=challenge.status,
        created_at=challenge.created_at,
        updated_at=challenge.updated_at,
        group=group_schema,
        creator=creator_schema,
    )


async def list_active_challenges(
    session: AsyncSession,
    current_user_id: uuid.UUID | None,
) -> list[ChallengeAuthResponse] | list[ChallengePublicResponse]:
    """List ACTIVE challenges with group, creator, and optionally current user's participation."""
    stmt = (
        select(Challenge)
        .where(Challenge.status == ChallengeStatus.ACTIVE)
        .options(selectinload(Challenge.group), selectinload(Challenge.creator))
        .order_by(Challenge.created_at.desc())
    )
    challenges = list((await session.scalars(stmt)).all())

    if current_user_id is None:
        return [
            item
            for c in challenges
            if isinstance(item := _to_challenge_response(c, None), ChallengePublicResponse)
        ]

    challenge_ids = [c.id for c in challenges]
    participation_map: dict[uuid.UUID, list[ChallengeParticipationStatusSchema]] = {cid: [] for cid in challenge_ids}
    if challenge_ids:
        p_stmt = (
            select(ChallengeParticipation)
            .where(
                ChallengeParticipation.user_id == current_user_id,
                ChallengeParticipation.challenge_id.in_(challenge_ids),
            )
            .order_by(ChallengeParticipation.created_at.desc())
        )
        for row in (await session.scalars(p_stmt)).all():
            participation_map[row.challenge_id].append(ChallengeParticipationStatusSchema(status=row.status))

    return [
        item
        for c in challenges
        if isinstance(
            item := _to_challenge_response(c, participation_map.get(c.id, [])),
            ChallengeAuthResponse,
        )
    ]


async def get_challenge_by_id(
    session: AsyncSession,
    challenge_id: str,
    current_user_id: uuid.UUID | None,
) -> ChallengeAuthResponse | ChallengePublicResponse:
    """Fetch a single challenge by ID with optional user participation status."""
    try:
        cid = uuid.UUID(challenge_id)
    except ValueError as exc:
        raise AppError(404, "Challenge not found") from exc

    stmt = (
        select(Challenge)
        .where(Challenge.id == cid)
        .options(selectinload(Challenge.group), selectinload(Challenge.creator))
        .limit(1)
    )
    challenge = await session.scalar(stmt)
    if challenge is None:
        raise AppError(404, "Challenge not found")

    if current_user_id is None:
        return _to_challenge_response(challenge, None)

    p_stmt = (
        select(ChallengeParticipation)
        .where(
            ChallengeParticipation.user_id == current_user_id,
            ChallengeParticipation.challenge_id == challenge.id,
        )
        .order_by(ChallengeParticipation.created_at.desc())
    )
    participations = [
        ChallengeParticipationStatusSchema(status=row.status)
        for row in (await session.scalars(p_stmt)).all()
    ]
    return _to_challenge_response(challenge, participations)


async def create_daily_challenge_check_in(
    session: AsyncSession,
    user_id: uuid.UUID,
    raw_status: str,
) -> CheckInResponse:
    """Submit a daily check-in for the user's most recent JOINED active challenge participation."""
    if raw_status not in ALLOWED_DAILY_STATUSES:
        raise AppError(400, "Invalid status value")

    status_enum = DailyParticipationStatus(raw_status)
    p_stmt = (
        select(ChallengeParticipation)
        .join(Challenge, ChallengeParticipation.challenge_id == Challenge.id)
        .where(
            ChallengeParticipation.user_id == user_id,
            ChallengeParticipation.status == ParticipationStatus.JOINED,
            Challenge.status == ChallengeStatus.ACTIVE,
        )
        .order_by(ChallengeParticipation.created_at.desc())
        .limit(1)
    )
    participation = await session.scalar(p_stmt)
    if participation is None:
        raise AppError(403, "No active challenge participation found")

    check_in_date = utc_day_start()
    existing_id = await session.scalar(
        select(ChallengeCheckIn.id).where(
            ChallengeCheckIn.participation_id == participation.id,
            ChallengeCheckIn.check_in_date == check_in_date,
        )
    )
    if existing_id is not None:
        raise AppError(409, "Check-in already submitted for today")

    new_check_in = ChallengeCheckIn(
        challenge_id=participation.challenge_id,
        participation_id=participation.id,
        check_in_date=check_in_date,
        participation_status=status_enum,
    )
    session.add(new_check_in)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError(409, "Check-in already submitted for today") from exc

    total_check_ins = int(
        (
            await session.scalar(
                select(func.count(ChallengeCheckIn.id)).where(
                    ChallengeCheckIn.participation_id == participation.id
                )
            )
        )
        or 0
    )
    completed_count = int(
        (
            await session.scalar(
                select(func.count(ChallengeCheckIn.id)).where(
                    ChallengeCheckIn.participation_id == participation.id,
                    ChallengeCheckIn.participation_status == DailyParticipationStatus.COMPLETED,
                )
            )
        )
        or 0
    )
    partial_count = int(
        (
            await session.scalar(
                select(func.count(ChallengeCheckIn.id)).where(
                    ChallengeCheckIn.participation_id == participation.id,
                    ChallengeCheckIn.participation_status == DailyParticipationStatus.PARTIAL,
                )
            )
        )
        or 0
    )
    skipped_count = int(
        (
            await session.scalar(
                select(func.count(ChallengeCheckIn.id)).where(
                    ChallengeCheckIn.participation_id == participation.id,
                    ChallengeCheckIn.participation_status == DailyParticipationStatus.SKIPPED,
                )
            )
        )
        or 0
    )
    latest_row = await session.scalar(
        select(ChallengeCheckIn)
        .where(ChallengeCheckIn.participation_id == participation.id)
        .order_by(ChallengeCheckIn.check_in_date.desc())
        .limit(1)
    )

    return CheckInResponse(
        participation_id=participation.id,
        challenge_id=participation.challenge_id,
        participation_status=participation.status,
        latest_check_in=(
            LatestCheckInSchema(date=latest_row.check_in_date, status=latest_row.participation_status)
            if latest_row is not None
            else None
        ),
        counts=CheckInCountsSchema(
            total=total_check_ins,
            completed=completed_count,
            partial=partial_count,
            skipped=skipped_count,
        ),
    )


async def _resolve_or_create_default_active_challenge(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> tuple[uuid.UUID, uuid.UUID]:
    existing = await session.execute(
        select(Challenge.id, Challenge.group_id)
        .where(Challenge.status == ChallengeStatus.ACTIVE)
        .order_by(Challenge.created_at.asc())
        .limit(1)
    )
    row = existing.first()
    if row is not None:
        return row[0], row[1]

    group_id = await session.scalar(
        select(CommunityGroup.id).where(CommunityGroup.name == "General Challenges").limit(1)
    )
    if group_id is None:
        group = CommunityGroup(
            name="General Challenges",
            description="Default group for challenge enrollment.",
            owner_id=user_id,
        )
        session.add(group)
        await session.flush()
        group_id = group.id

    starts_at = utc_day_start()
    ends_at = starts_at + timedelta(days=30)
    challenge = Challenge(
        group_id=group_id,
        creator_id=user_id,
        title="Starter 30-Day Challenge",
        description="Default challenge created during enrollment.",
        daily_task_description="Complete one action toward your goal and check in.",
        starts_at=starts_at,
        ends_at=ends_at,
        status=ChallengeStatus.ACTIVE,
    )
    session.add(challenge)
    await session.flush()
    return challenge.id, challenge.group_id


async def enroll_user_in_challenge(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> EnrollChallengeResponse:
    """Enroll the authenticated user in the default ACTIVE challenge within one transaction."""
    user = await session.scalar(select(User.id).where(User.id == user_id).limit(1))
    if user is None:
        raise AppError(404, "User not found")

    challenge_id, group_id = await _resolve_or_create_default_active_challenge(session, user_id)

    now = utcnow()
    upsert_stmt = (
        pg_insert(ChallengeParticipation)
        .values(
            id=uuid.uuid4(),
            challenge_id=challenge_id,
            user_id=user_id,
            status=ParticipationStatus.JOINED,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[ChallengeParticipation.challenge_id, ChallengeParticipation.user_id],
            set_={
                "status": ParticipationStatus.JOINED,
                "updatedAt": now,
            },
        )
        .returning(
            ChallengeParticipation.id,
            ChallengeParticipation.status,
            ChallengeParticipation.created_at,
            ChallengeParticipation.updated_at,
        )
    )
    p_row = (await session.execute(upsert_stmt)).one()
    await session.commit()

    return EnrollChallengeResponse(
        user_id=user_id,
        enrolled=True,
        challenge_id=challenge_id,
        group_id=group_id,
        participation=ParticipationDetailSchema(
            id=p_row.id,
            status=p_row.status,
            created_at=p_row.created_at,
            updated_at=p_row.updated_at,
        ),
    )


def _clamp_count(value: float) -> int:
    if not math.isfinite(float(value)):
        return 0
    return max(0, math.floor(float(value)))


def generate_weekly_reflection(payload: WeeklyReflectionRequest) -> WeeklyReflectionResponse:
    """Generate deterministic weekly challenge reflection insights and next-step suggestion."""
    total_check_ins = _clamp_count(payload.total_check_ins)
    completed_count = _clamp_count(payload.completed_count)
    partial_count = _clamp_count(payload.partial_count)
    skipped_count = _clamp_count(payload.skipped_count)

    tracked_total = max(total_check_ins, completed_count + partial_count + skipped_count)
    effective_completed = completed_count + partial_count

    if tracked_total == 0:
        completion_rate: int | float = 0
    else:
        rounded = round((effective_completed / tracked_total) * 100, 1)
        completion_rate = int(rounded) if rounded.is_integer() else rounded

    if completion_rate >= 80:
        consistency_insight = f"You showed strong consistency this week with a {completion_rate}% completion rate."
        suggestion = (
            "Keep your current routine, and add one small stretch goal: "
            "complete your check-in at the same time each day."
        )
    elif completion_rate >= 50:
        consistency_insight = (
            f"You kept momentum this week with a {completion_rate}% completion rate and steady effort."
        )
        suggestion = (
            "Choose one anchor habit for next week, and commit to a short check-in "
            "right after it to make consistency easier."
        )
    else:
        consistency_insight = (
            "You still showed up this week, and every check-in builds momentum for next week."
        )
        suggestion = (
            "Start with a lighter target next week: aim for one simple action per day "
            "and mark it as PARTIAL when time is tight."
        )

    if completed_count > 0:
        wins_insight = (
            f"You logged {completed_count} fully completed day{'' if completed_count == 1 else 's'}, "
            "which is meaningful progress."
        )
    else:
        wins_insight = (
            "You may not have had a fully completed day yet, but your check-ins still show commitment."
        )

    if partial_count > 0:
        recovery_insight = (
            f"{partial_count} partial check-in{'' if partial_count == 1 else 's'} "
            "show that you stayed engaged even on busy days."
        )
    elif skipped_count > 0:
        recovery_insight = (
            f"You had {skipped_count} skipped day{'' if skipped_count == 1 else 's'}, "
            "and naming that honestly is a strong reset signal."
        )
    else:
        recovery_insight = (
            "You maintained a clean check-in pattern this week, which is a great base to keep building from."
        )

    week_label = payload.week_label.strip() if isinstance(payload.week_label, str) and payload.week_label.strip() else "Current Week"

    return WeeklyReflectionResponse(
        challenge_id=payload.challenge_id,
        week_label=week_label,
        metrics=WeeklyReflectionMetricsSchema(
            total_check_ins=tracked_total,
            completed_count=completed_count,
            partial_count=partial_count,
            skipped_count=skipped_count,
            completion_rate=completion_rate,
        ),
        insights=[consistency_insight, wins_insight, recovery_insight],
        suggestion=suggestion,
    )
