from __future__ import annotations

import math
import re
import uuid
from datetime import timedelta

from sqlalchemy import func, select, update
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
    ChallengeCountSchema,
    ChallengeCreatorSchema,
    ChallengeGroupSchema,
    ChallengeParticipationCheckInSchema,
    ChallengeParticipationStatusSchema,
    ChallengePublicResponse,
    CheckInCountsSchema,
    CheckInResponse,
    EnrollChallengeResponse,
    JoinChallengeResponse,
    JoinParticipationSchema,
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
_UUID_V1_8_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_VALID_CHALLENGE_CATEGORIES = frozenset(
    {"FITNESS", "NUTRITION", "HYDRATION", "MENTAL_WELLNESS", "DAILY_CONSISTENCY"}
)
_VALID_CHALLENGE_DIFFICULTIES = frozenset({"BEGINNER", "INTERMEDIATE", "ADVANCED"})


def normalize_challenge_category(value: str) -> str:
    """Mirror Node challengeCategory normalization in src/routes/challenges.ts."""
    normalized = re.sub(r"[\s-]+", "_", value.strip().upper())
    return normalized if normalized in _VALID_CHALLENGE_CATEGORIES else "DAILY_CONSISTENCY"


def normalize_challenge_difficulty(value: str) -> str:
    """Mirror Node challengeDifficulty normalization in src/routes/challenges.ts."""
    normalized = value.strip().upper()
    return normalized if normalized in _VALID_CHALLENGE_DIFFICULTIES else "BEGINNER"


def _to_challenge_response(
    challenge: Challenge,
    participations: list[ChallengeParticipationStatusSchema] | None,
    participation_count: int,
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
    reward = (
        challenge.reward
        if challenge.reward is not None
        else (challenge.reward_badge if challenge.reward_badge is not None else f"{challenge.reward_points} points")
    )
    count_schema = ChallengeCountSchema(participations=participation_count)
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
            category=normalize_challenge_category(challenge.category),
            difficulty=normalize_challenge_difficulty(challenge.difficulty),
            duration_days=challenge.duration_days,
            reward=reward,
            daily_tasks=challenge.daily_tasks,
            reward_badge=challenge.reward_badge,
            reward_points=challenge.reward_points,
            image_url=challenge.image_url,
            created_at=challenge.created_at,
            updated_at=challenge.updated_at,
            group=group_schema,
            creator=creator_schema,
            _count=count_schema,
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
        category=normalize_challenge_category(challenge.category),
        difficulty=normalize_challenge_difficulty(challenge.difficulty),
        duration_days=challenge.duration_days,
        reward=reward,
        daily_tasks=challenge.daily_tasks,
        reward_badge=challenge.reward_badge,
        reward_points=challenge.reward_points,
        image_url=challenge.image_url,
        created_at=challenge.created_at,
        updated_at=challenge.updated_at,
        group=group_schema,
        creator=creator_schema,
        _count=count_schema,
    )


async def _load_participation_counts(
    session: AsyncSession,
    challenge_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    if not challenge_ids:
        return {}
    rows = (
        await session.execute(
            select(ChallengeParticipation.challenge_id, func.count(ChallengeParticipation.id))
            .where(ChallengeParticipation.challenge_id.in_(challenge_ids))
            .group_by(ChallengeParticipation.challenge_id)
        )
    ).all()
    return {cid: int(cnt) for cid, cnt in rows}


def _to_participation_schema(row: ChallengeParticipation) -> ChallengeParticipationStatusSchema:
    sorted_check_ins = sorted(row.check_ins, key=lambda item: item.check_in_date, reverse=True)
    return ChallengeParticipationStatusSchema(
        status=row.status,
        created_at=row.created_at,
        check_ins=[
            ChallengeParticipationCheckInSchema(
                check_in_date=item.check_in_date,
                participation_status=item.participation_status,
            )
            for item in sorted_check_ins
        ],
    )


async def list_active_challenges(
    session: AsyncSession,
    current_user_id: uuid.UUID | None,
) -> list[ChallengeAuthResponse] | list[ChallengePublicResponse]:
    """List ACTIVE challenges with group, creator, counts, and optionally current user's participation."""
    stmt = (
        select(Challenge)
        .where(Challenge.status == ChallengeStatus.ACTIVE)
        .options(selectinload(Challenge.group), selectinload(Challenge.creator))
        .order_by(Challenge.created_at.desc())
    )
    challenges = list((await session.scalars(stmt)).all())
    challenge_ids = [c.id for c in challenges]
    counts_map = await _load_participation_counts(session, challenge_ids)

    if current_user_id is None:
        return [
            item
            for c in challenges
            if isinstance(item := _to_challenge_response(c, None, counts_map.get(c.id, 0)), ChallengePublicResponse)
        ]

    participation_map: dict[uuid.UUID, list[ChallengeParticipationStatusSchema]] = {cid: [] for cid in challenge_ids}
    if challenge_ids:
        p_stmt = (
            select(ChallengeParticipation)
            .where(
                ChallengeParticipation.user_id == current_user_id,
                ChallengeParticipation.challenge_id.in_(challenge_ids),
            )
            .options(selectinload(ChallengeParticipation.check_ins))
            .order_by(ChallengeParticipation.created_at.desc())
        )
        for row in (await session.scalars(p_stmt)).all():
            participation_map[row.challenge_id].append(_to_participation_schema(row))

    return [
        item
        for c in challenges
        if isinstance(
            item := _to_challenge_response(c, participation_map.get(c.id, []), counts_map.get(c.id, 0)),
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

    counts_map = await _load_participation_counts(session, [challenge.id])
    p_count = counts_map.get(challenge.id, 0)

    if current_user_id is None:
        return _to_challenge_response(challenge, None, p_count)

    p_stmt = (
        select(ChallengeParticipation)
        .where(
            ChallengeParticipation.user_id == current_user_id,
            ChallengeParticipation.challenge_id == challenge.id,
        )
        .options(selectinload(ChallengeParticipation.check_ins))
        .order_by(ChallengeParticipation.created_at.desc())
    )
    participations = [_to_participation_schema(row) for row in (await session.scalars(p_stmt)).all()]
    return _to_challenge_response(challenge, participations, p_count)


async def create_daily_challenge_check_in(
    session: AsyncSession,
    user_id: uuid.UUID,
    raw_status: str,
    challenge_id: str | None = None,
    challenge_id_provided: bool = False,
) -> CheckInResponse:
    """Submit a daily check-in for the target (or most recent) JOINED active challenge participation."""
    # Decision D3: match Node's exact error message for invalid status OR non-UUID/null challengeId.
    if (
        raw_status not in ALLOWED_DAILY_STATUSES
        or (challenge_id_provided and challenge_id is None)
        or (challenge_id is not None and not _UUID_V1_8_RE.match(challenge_id))
    ):
        raise AppError(400, "status must be one of COMPLETED, PARTIAL, SKIPPED")

    status_enum = DailyParticipationStatus(raw_status)
    filters = [
        ChallengeParticipation.user_id == user_id,
        ChallengeParticipation.status == ParticipationStatus.JOINED,
        Challenge.status == ChallengeStatus.ACTIVE,
    ]
    if challenge_id is not None:
        filters.append(ChallengeParticipation.challenge_id == uuid.UUID(challenge_id))
    p_stmt = (
        select(ChallengeParticipation)
        .join(Challenge, ChallengeParticipation.challenge_id == Challenge.id)
        .where(*filters)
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


def is_valid_challenge_uuid(value: str) -> bool:
    """Validate UUID v1-v8 format matching Node isUuid in src/routes/challenges.ts."""
    return bool(_UUID_V1_8_RE.match(value))


async def join_challenge(
    session: AsyncSession,
    user_id: uuid.UUID,
    challenge_id: str,
) -> JoinChallengeResponse:
    """Join an ACTIVE challenge (idempotent upsert setting status to JOINED)."""
    if not is_valid_challenge_uuid(challenge_id):
        raise AppError(400, "Invalid challenge id")
    challenge_uuid = uuid.UUID(challenge_id)

    active = (
        await session.execute(
            select(Challenge.id).where(
                Challenge.id == challenge_uuid,
                Challenge.status == ChallengeStatus.ACTIVE,
            )
        )
    ).scalar_one_or_none()
    if active is None:
        raise AppError(404, "Active challenge not found")

    now = utcnow()
    stmt = (
        pg_insert(ChallengeParticipation)
        .values(
            id=uuid.uuid4(),
            challenge_id=challenge_uuid,
            user_id=user_id,
            status=ParticipationStatus.JOINED,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[ChallengeParticipation.challenge_id, ChallengeParticipation.user_id],
            set_={"status": ParticipationStatus.JOINED, "updated_at": now},
        )
    )
    await session.execute(stmt)
    await session.commit()

    participation = (
        await session.execute(
            select(ChallengeParticipation).where(
                ChallengeParticipation.challenge_id == challenge_uuid,
                ChallengeParticipation.user_id == user_id,
            )
        )
    ).scalar_one()
    return JoinChallengeResponse(
        participation=JoinParticipationSchema(
            id=participation.id,
            challenge_id=participation.challenge_id,
            user_id=participation.user_id,
            status=participation.status,
            created_at=participation.created_at,
            updated_at=participation.updated_at,
        )
    )


async def leave_challenge(
    session: AsyncSession,
    user_id: uuid.UUID,
    challenge_id: str,
) -> None:
    """Leave a challenge by setting JOINED participation to DROPPED."""
    if not is_valid_challenge_uuid(challenge_id):
        raise AppError(400, "Invalid challenge id")
    challenge_uuid = uuid.UUID(challenge_id)
    await session.execute(
        update(ChallengeParticipation)
        .where(
            ChallengeParticipation.challenge_id == challenge_uuid,
            ChallengeParticipation.user_id == user_id,
            ChallengeParticipation.status == ParticipationStatus.JOINED,
        )
        .values(status=ParticipationStatus.DROPPED, updated_at=utcnow())
    )
    await session.commit()
