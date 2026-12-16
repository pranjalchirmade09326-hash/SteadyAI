from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.base import utcnow
from app.models.challenge import Challenge, ChallengeParticipation, CommunityGroup
from app.models.enums import ChallengeStatus, ParticipationStatus
from app.models.user import User
from app.schemas.onboarding import (
    OnboardingChallengeSummary,
    OnboardingGroupSummary,
    OnboardingParticipationSummary,
    OnboardingResponse,
)


@dataclass(frozen=True, slots=True)
class GroupRule:
    """Matched onboarding community group rule."""

    name: str
    description: str


def _build_username(user_id: str, email: str | None) -> str:
    local = email.split("@")[0] if email else "user"
    base = re.sub(r"[^a-zA-Z0-9_]", "", local).lower()
    return f"{base}_{user_id.replace('-', '')[:8]}"


def _normalize_text(value: str) -> str:
    return value.strip().lower()


def _has_any(text: str, tokens: tuple[str, ...]) -> bool:
    return any(token in text for token in tokens)


def has_plant_based_preference(preferences: list[str]) -> bool:
    """Return True if any dietary preference references plant-based eating."""
    return any(_has_any(_normalize_text(item), ("vegan", "vegetarian", "plant")) for item in preferences)


def has_limited_time(time_availability: str) -> bool:
    """Return True if time availability contains busy/short/limited or first number <= 30."""
    normalized = _normalize_text(time_availability)
    if _has_any(normalized, ("busy", "short", "limited")):
        return True
    match = re.search(r"\d+", normalized)
    if not match:
        return False
    return int(match.group(0)) <= 30


def resolve_group_rule(
    *,
    primary_goal: str,
    experience_level: str,
    dietary_preferences: list[str],
    time_availability: str,
) -> GroupRule:
    """Apply onboarding keyword priority rules verbatim from onboarding.service.ts."""
    norm_goal = _normalize_text(primary_goal)
    norm_exp = _normalize_text(experience_level)

    if _has_any(norm_goal, ("strength", "muscle", "performance")):
        return GroupRule(
            name="Strength Builders",
            description="Focused on progressive strength and performance habits.",
        )

    if _has_any(norm_goal, ("weight", "fat", "lose")):
        return GroupRule(
            name="Fat Loss Circle",
            description="Focused on sustainable fat-loss and consistency.",
        )

    if has_plant_based_preference(dietary_preferences):
        return GroupRule(
            name="Plant Powered Crew",
            description="Plant-based members sharing practical training and meal habits.",
        )

    if _has_any(norm_exp, ("beginner", "new")):
        return GroupRule(
            name="Foundations Crew",
            description="Beginner-friendly accountability for building core routines.",
        )

    if has_limited_time(time_availability):
        return GroupRule(
            name="Busy Momentum",
            description="Short, high-consistency habits for busy schedules.",
        )

    return GroupRule(
        name="Consistency Club",
        description="General wellness group focused on daily consistency.",
    )


def start_of_utc_day(dt_value: datetime) -> datetime:
    """Return midnight UTC of dt_value's UTC calendar date."""
    utc_dt = dt_value.replace(tzinfo=UTC) if dt_value.tzinfo is None else dt_value.astimezone(UTC)
    return datetime(utc_dt.year, utc_dt.month, utc_dt.day, tzinfo=UTC)


def _build_challenge_description(primary_goal: str, experience_level: str, time_availability: str) -> str:
    return " ".join(
        [
            "30-day guided challenge tailored from onboarding.",
            f"Primary goal: {primary_goal}.",
            f"Experience: {experience_level}.",
            f"Time availability: {time_availability}.",
        ]
    )


async def complete_onboarding(
    db: AsyncSession,
    *,
    user_id: str,
    email: str | None,
    primary_goal: str,
    experience_level: str,
    dietary_preferences: list[str],
    time_availability: str,
) -> OnboardingResponse:
    """Persist onboarding profile, assign/create group and 30-day challenge, and upsert participation."""
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise AppError(400, "Invalid user ID") from exc

    group_rule = resolve_group_rule(
        primary_goal=primary_goal,
        experience_level=experience_level,
        dietary_preferences=dietary_preferences,
        time_availability=time_availability,
    )

    user = await db.scalar(select(User).where(User.id == uid).limit(1))
    if user is None:
        user = User(
            id=uid,
            email=email or f"{uid}@pending.local",
            username=_build_username(str(uid), email),
            primary_goal=primary_goal,
            experience_level=experience_level,
            dietary_preferences=list(dietary_preferences),
            time_availability=time_availability,
            onboarding_completed=True,
        )
        db.add(user)
    else:
        user.primary_goal = primary_goal
        user.experience_level = experience_level
        user.dietary_preferences = list(dietary_preferences)
        user.time_availability = time_availability
        user.onboarding_completed = True
    await db.flush()

    community_group = await db.scalar(
        select(CommunityGroup)
        .where(CommunityGroup.name == group_rule.name)
        .order_by(CommunityGroup.created_at.asc())
        .limit(1)
    )
    if community_group is None:
        community_group = CommunityGroup(
            name=group_rule.name,
            description=group_rule.description,
            owner_id=uid,
        )
        db.add(community_group)
        await db.flush()

    now = utcnow()
    challenge = await db.scalar(
        select(Challenge)
        .where(
            Challenge.group_id == community_group.id,
            Challenge.status == ChallengeStatus.ACTIVE,
            or_(Challenge.ends_at.is_(None), Challenge.ends_at >= now),
        )
        .order_by(Challenge.created_at.desc())
        .limit(1)
    )
    if challenge is None:
        starts_at = start_of_utc_day(now)
        ends_at = starts_at + timedelta(days=30)
        challenge = Challenge(
            group_id=community_group.id,
            creator_id=uid,
            title=f"{group_rule.name} 30-Day Challenge",
            description=_build_challenge_description(primary_goal, experience_level, time_availability),
            daily_task_description="Complete your daily plan and log your progress.",
            starts_at=starts_at,
            ends_at=ends_at,
            status=ChallengeStatus.ACTIVE,
        )
        db.add(challenge)
        await db.flush()

    upsert_stmt = (
        pg_insert(ChallengeParticipation)
        .values(
            id=uuid.uuid4(),
            challenge_id=challenge.id,
            user_id=uid,
            status=ParticipationStatus.JOINED,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["challengeId", "userId"],
            set_={
                "status": ParticipationStatus.JOINED,
                "updatedAt": now.replace(tzinfo=None),
            },
        )
        .returning(ChallengeParticipation.id)
    )
    participation_id = await db.scalar(upsert_stmt)
    await db.commit()

    await db.refresh(user)
    participation_row = await db.scalar(
        select(ChallengeParticipation).where(ChallengeParticipation.id == participation_id).limit(1)
    )

    participation_summary: OnboardingParticipationSummary | None = None
    if participation_row is not None:
        participation_summary = OnboardingParticipationSummary(
            id=str(participation_row.id),
            status=participation_row.status,
            created_at=participation_row.created_at,
            challenge=OnboardingChallengeSummary(
                id=str(challenge.id),
                title=challenge.title,
                description=challenge.description,
                daily_task_description=challenge.daily_task_description,
                starts_at=challenge.starts_at,
                ends_at=challenge.ends_at,
                status=challenge.status,
                group=OnboardingGroupSummary(
                    id=str(community_group.id),
                    name=community_group.name,
                    description=community_group.description,
                ),
            ),
        )

    participations_list = [participation_summary] if participation_summary is not None else []
    return OnboardingResponse(
        id=str(user.id),
        email=user.email,
        username=user.username,
        display_name=user.display_name,
        primary_goal=user.primary_goal,
        experience_level=user.experience_level,
        dietary_preferences=user.dietary_preferences,
        time_availability=user.time_availability,
        onboarding_completed=user.onboarding_completed,
        created_at=user.created_at,
        updated_at=user.updated_at,
        participations=participations_list,
        participation=participation_summary,
        assigned_community_group_id=str(community_group.id),
        assigned_challenge_id=str(challenge.id),
    )
