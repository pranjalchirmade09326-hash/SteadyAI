from __future__ import annotations

import math
import uuid
from datetime import UTC, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.timeutil import current_streak, day_key
from app.models.challenge import ChallengeCheckIn, ChallengeParticipation
from app.models.community import Post, Reaction
from app.models.enums import DailyParticipationStatus, HealthRecordType, PostType
from app.models.health import HealthRecord
from app.models.nutrition import NutritionEntry
from app.schemas.reports import (
    ReportChallengeSchema,
    ReportCommunitySchema,
    ReportFeedbackCountsSchema,
    ReportNutritionSchema,
    ReportPeriodSchema,
    ReportPostTypesSchema,
    ReportsOverviewResponse,
    ReportTrendPointSchema,
    ReportTrendsSchema,
    ReportWorkoutSchema,
)


def _num_or_int(val: float) -> int | float:
    return int(val) if float(val).is_integer() else val


async def get_reports_overview(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    days: int = 7,
) -> ReportsOverviewResponse:
    """Compute cross-domain member overview report & daily trends clamped to 1..30 days."""
    clamped_days = min(max(days, 1), 30)
    now = timeutil.utc_now()
    window_from = now - timedelta(days=clamped_days)

    active_participation_id = await session.scalar(
        select(ChallengeParticipation.id).where(ChallengeParticipation.user_id == user_id).limit(1)
    )

    check_ins = list(
        (
            await session.scalars(
                select(ChallengeCheckIn)
                .join(ChallengeParticipation, ChallengeCheckIn.participation_id == ChallengeParticipation.id)
                .where(
                    ChallengeParticipation.user_id == user_id,
                    ChallengeCheckIn.check_in_date >= window_from,
                )
                .order_by(ChallengeCheckIn.check_in_date.asc())
            )
        ).all()
    )
    all_check_ins = list(
        (
            await session.scalars(
                select(ChallengeCheckIn)
                .join(ChallengeParticipation, ChallengeCheckIn.participation_id == ChallengeParticipation.id)
                .where(ChallengeParticipation.user_id == user_id)
                .order_by(ChallengeCheckIn.check_in_date.desc())
            )
        ).all()
    )

    ci_completed = sum(1 for c in check_ins if c.participation_status == DailyParticipationStatus.COMPLETED)
    ci_partial = sum(1 for c in check_ins if c.participation_status == DailyParticipationStatus.PARTIAL)
    ci_skipped = sum(1 for c in check_ins if c.participation_status == DailyParticipationStatus.SKIPPED)
    ci_total = len(check_ins)
    if ci_total == 0:
        ci_rate: int | float = 0
    else:
        ci_rate = _num_or_int(round((ci_completed + ci_partial) / ci_total, 3))

    streak_days = current_streak(
        {day_key(c.check_in_date) for c in all_check_ins if c.participation_status != DailyParticipationStatus.SKIPPED},
        now=now,
    )

    nutrition_rows = list(
        (
            await session.scalars(
                select(NutritionEntry)
                .where(NutritionEntry.user_id == user_id, NutritionEntry.consumed_at >= window_from)
                .order_by(NutritionEntry.consumed_at.asc())
            )
        ).all()
    )
    nut_entries = len(nutrition_rows)
    nut_cals = sum(int(e.total_calories or 0) for e in nutrition_rows)
    nut_pro = _num_or_int(round(sum(float(e.total_protein_g or 0) for e in nutrition_rows), 2))
    nut_carb = _num_or_int(round(sum(float(e.total_carbs_g or 0) for e in nutrition_rows), 2))
    nut_fat = _num_or_int(round(sum(float(e.total_fat_g or 0) for e in nutrition_rows), 2))
    avg_cal = math.floor((nut_cals / nut_entries) + 0.5) if nut_entries > 0 else 0

    workout_rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(
                    HealthRecord.user_id == user_id,
                    HealthRecord.type == HealthRecordType.WORKOUT,
                    HealthRecord.start_time >= window_from,
                )
                .order_by(HealthRecord.start_time.asc())
            )
        ).all()
    )
    wo_sessions = len(workout_rows)
    wo_minutes = sum(round(float(r.value or 0)) for r in workout_rows)
    avg_wo_min = math.floor((wo_minutes / wo_sessions) + 0.5) if wo_sessions > 0 else 0

    wo_comp_rates: list[float] = []
    fb_easy = 0
    fb_right = 0
    fb_hard = 0
    for r in workout_rows:
        meta = r.metadata_json if isinstance(r.metadata_json, dict) else {}
        fb = meta.get("feedback")
        if fb == "TOO_EASY":
            fb_easy += 1
        elif fb == "JUST_RIGHT":
            fb_right += 1
        elif fb == "TOO_HARD":
            fb_hard += 1
        comp = meta.get("completedExercises")
        tot = meta.get("totalExercises")
        if (
            isinstance(comp, (int, float))
            and isinstance(tot, (int, float))
            and not isinstance(comp, bool)
            and not isinstance(tot, bool)
            and tot > 0
        ):
            wo_comp_rates.append(min(max(float(comp) / float(tot), 0.0), 1.0))

    avg_wo_comp: int | float = _num_or_int(round(sum(wo_comp_rates) / len(wo_comp_rates), 3)) if wo_comp_rates else 0

    authored_posts = list(
        (
            await session.scalars(
                select(Post)
                .where(Post.author_id == user_id, Post.created_at >= window_from)
                .order_by(Post.created_at.asc())
            )
        ).all()
    )
    all_authored_ids = list((await session.scalars(select(Post.id).where(Post.author_id == user_id))).all())

    reactions_given = int(
        (
            await session.scalar(
                select(func.count(Reaction.id)).where(Reaction.user_id == user_id, Reaction.created_at >= window_from)
            )
        )
        or 0
    )
    reactions_received = 0
    replies_received = 0
    if all_authored_ids:
        reactions_received = int(
            (
                await session.scalar(
                    select(func.count(Reaction.id)).where(
                        Reaction.post_id.in_(all_authored_ids),
                        Reaction.created_at >= window_from,
                    )
                )
            )
            or 0
        )
        replies_received = int(
            (
                await session.scalar(
                    select(func.count(Post.id)).where(
                        Post.parent_post_id.in_(all_authored_ids),
                        Post.created_at >= window_from,
                    )
                )
            )
            or 0
        )

    today_utc = now.astimezone(UTC).date()
    trend_dates = [(today_utc - timedelta(days=offset)).isoformat() for offset in range(clamped_days - 1, -1, -1)]

    ci_by_day: dict[str, int] = {d: 0 for d in trend_dates}
    for ci in check_ins:
        if ci.participation_status in {DailyParticipationStatus.COMPLETED, DailyParticipationStatus.PARTIAL}:
            dk = day_key(ci.check_in_date)
            if dk in ci_by_day:
                ci_by_day[dk] += 1

    cal_by_day: dict[str, int] = {d: 0 for d in trend_dates}
    for ne in nutrition_rows:
        dk = day_key(ne.consumed_at)
        if dk in cal_by_day:
            cal_by_day[dk] += int(ne.total_calories or 0)

    wo_by_day: dict[str, int] = {d: 0 for d in trend_dates}
    for wo in workout_rows:
        dk = day_key(wo.start_time)
        if dk in wo_by_day:
            wo_by_day[dk] += round(float(wo.value or 0))

    post_by_day: dict[str, int] = {d: 0 for d in trend_dates}
    for post in authored_posts:
        dk = day_key(post.created_at)
        if dk in post_by_day:
            post_by_day[dk] += 1

    return ReportsOverviewResponse(
        period=ReportPeriodSchema(days=clamped_days, period_from=window_from, to=now),
        challenge=ReportChallengeSchema(
            active_participation=active_participation_id is not None,
            total_check_ins=ci_total,
            completed=ci_completed,
            partial=ci_partial,
            skipped=ci_skipped,
            completion_rate=ci_rate,
            current_streak_days=streak_days,
        ),
        nutrition=ReportNutritionSchema(
            entries=nut_entries,
            calories=nut_cals,
            protein_g=nut_pro,
            carbs_g=nut_carb,
            fat_g=nut_fat,
            avg_calories_per_entry=avg_cal,
        ),
        workout=ReportWorkoutSchema(
            sessions=wo_sessions,
            total_minutes=wo_minutes,
            avg_minutes_per_session=avg_wo_min,
            avg_completion_rate=avg_wo_comp,
            feedback=ReportFeedbackCountsSchema(too_easy=fb_easy, just_right=fb_right, too_hard=fb_hard),
        ),
        community=ReportCommunitySchema(
            posts=len(authored_posts),
            post_types=ReportPostTypesSchema(
                win=sum(1 for p in authored_posts if p.type == PostType.WIN),
                question=sum(1 for p in authored_posts if p.type == PostType.QUESTION),
                check_in=sum(1 for p in authored_posts if p.type == PostType.CHECK_IN),
            ),
            reactions_given=reactions_given,
            reactions_received=reactions_received,
            replies_received=replies_received,
        ),
        trends=ReportTrendsSchema(
            days=clamped_days,
            check_ins_completed=[
                ReportTrendPointSchema(date=d, label=d[5:], value=ci_by_day[d]) for d in trend_dates
            ],
            calories=[ReportTrendPointSchema(date=d, label=d[5:], value=cal_by_day[d]) for d in trend_dates],
            workout_minutes=[
                ReportTrendPointSchema(date=d, label=d[5:], value=wo_by_day[d]) for d in trend_dates
            ],
            community_posts=[
                ReportTrendPointSchema(date=d, label=d[5:], value=post_by_day[d]) for d in trend_dates
            ],
        ),
    )
