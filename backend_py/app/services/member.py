from __future__ import annotations

import math
import uuid
from datetime import UTC, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.core.timeutil import current_streak, day_key, utc_day_start
from app.models.base import utcnow
from app.models.challenge import ChallengeCheckIn, ChallengeParticipation
from app.models.enums import (
    CoachFeedbackStatus,
    DailyParticipationStatus,
    HealthRecordType,
    NotificationDeliveryStatus,
    NotificationType,
)
from app.models.health import HealthRecord
from app.models.notification import NotificationDispatchLog
from app.models.nutrition import NutritionDailySummary, NutritionEntry, UserNutritionGoal, WaterIntakeLog
from app.models.store import CoachFeedbackRequest
from app.schemas.member import (
    CheckInStatusSchema,
    CoachFeedbackItemSchema,
    CoachNotificationItemSchema,
    DailyTaskSchema,
    DashboardCoachFeedbackSchema,
    DashboardNutritionSchema,
    DashboardWorkoutsSchema,
    HealthRecordHistoryItemSchema,
    LogWaterResponse,
    MemberCoachFeedbackResponse,
    MemberDashboardResponse,
    ProgressSummarySchema,
    RecentActivitySchema,
    WaterLogEntrySchema,
)
from app.services.workouts import WORKOUT_PREFERENCES_EXTERNAL_ID, WORKOUT_SESSION_PREFIX


def _num_or_zero(val: Decimal | float | None) -> int | float:
    if val is None:
        return 0
    fval = float(val)
    return int(fval) if fval.is_integer() else fval


def _coach_feedback_notification_filter(user_id: uuid.UUID) -> object:
    return and_(
        NotificationDispatchLog.user_id == user_id,
        NotificationDispatchLog.status == NotificationDeliveryStatus.SENT,
        or_(
            NotificationDispatchLog.type == NotificationType.COACH_FEEDBACK,
            NotificationDispatchLog.payload["type"].astext == NotificationType.COACH_FEEDBACK.value,
        ),
    )


async def get_member_dashboard(session: AsyncSession, user_id: uuid.UUID) -> MemberDashboardResponse:
    """Assemble member dashboard progress, tasks, activity, coach feedback, workouts, and nutrition."""
    now = timeutil.utc_now()
    day_start = utc_day_start(now)
    day_end = day_start + timedelta(days=1)

    check_ins = list(
        (
            await session.scalars(
                select(ChallengeCheckIn)
                .join(ChallengeParticipation, ChallengeCheckIn.participation_id == ChallengeParticipation.id)
                .where(ChallengeParticipation.user_id == user_id)
                .order_by(ChallengeCheckIn.check_in_date.desc())
            )
        ).all()
    )

    total_check_ins = len(check_ins)
    completed_or_partial = sum(
        1
        for ci in check_ins
        if ci.participation_status in {DailyParticipationStatus.COMPLETED, DailyParticipationStatus.PARTIAL}
    )
    if total_check_ins == 0:
        completion_rate: int | float = 0
    else:
        raw_rate = round(completed_or_partial / total_check_ins, 2)
        completion_rate = int(raw_rate) if raw_rate.is_integer() else raw_rate

    check_in_days = {
        day_key(ci.check_in_date)
        for ci in check_ins
        if ci.participation_status != DailyParticipationStatus.SKIPPED
    }
    streak_days = current_streak(check_in_days, now=now)

    today_check_in = next((ci for ci in check_ins if day_start <= ci.check_in_date.replace(tzinfo=UTC) < day_end), None)
    latest_check_in = check_ins[0] if check_ins else None

    workout_rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(
                    HealthRecord.user_id == user_id,
                    HealthRecord.type == HealthRecordType.WORKOUT,
                    HealthRecord.external_record_id != WORKOUT_PREFERENCES_EXTERNAL_ID,
                    or_(
                        HealthRecord.external_record_id.startswith(WORKOUT_SESSION_PREFIX),
                        HealthRecord.metadata_json["metric"].astext == "workout_session",
                    ),
                )
                .order_by(HealthRecord.start_time.desc())
            )
        ).all()
    )
    total_workout_minutes = sum(round(float(r.value or 0)) for r in workout_rows)
    has_workout_today = any(day_start <= r.start_time.replace(tzinfo=UTC) < day_end for r in workout_rows)

    nutrition_today_entries = list(
        (
            await session.scalars(
                select(NutritionEntry)
                .where(
                    NutritionEntry.user_id == user_id,
                    NutritionEntry.consumed_at >= day_start,
                    NutritionEntry.consumed_at < day_end,
                )
                .order_by(NutritionEntry.consumed_at.desc())
            )
        ).all()
    )
    goal = await session.scalar(select(UserNutritionGoal).where(UserNutritionGoal.user_id == user_id).limit(1))
    water_sum = await session.scalar(
        select(func.coalesce(func.sum(WaterIntakeLog.amount_ml), 0)).where(
            WaterIntakeLog.user_id == user_id,
            WaterIntakeLog.logged_at >= day_start,
            WaterIntakeLog.logged_at < day_end,
        )
    )

    cal_sum = sum(int(e.total_calories or 0) for e in nutrition_today_entries)
    prot_sum = sum(float(e.total_protein_g or 0) for e in nutrition_today_entries)
    carb_sum = sum(float(e.total_carbs_g or 0) for e in nutrition_today_entries)
    fat_sum = sum(float(e.total_fat_g or 0) for e in nutrition_today_entries)

    # Note Q6: member dashboard keeps 2200/160/220/70/3000 defaults when user goal is absent.
    target_calories = goal.daily_calorie_target if goal is not None else 2200
    target_protein = _num_or_zero(goal.daily_protein_g) if goal is not None and goal.daily_protein_g is not None else 160
    target_carbs = _num_or_zero(goal.daily_carbs_g) if goal is not None and goal.daily_carbs_g is not None else 220
    target_fat = _num_or_zero(goal.daily_fat_g) if goal is not None and goal.daily_fat_g is not None else 70
    target_water = goal.daily_water_ml if goal is not None else 3000

    coach_notifs = list(
        (
            await session.scalars(
                select(NotificationDispatchLog)
                .where(_coach_feedback_notification_filter(user_id))  # type: ignore[arg-type]
                .order_by(NotificationDispatchLog.dispatched_at_utc.desc())
                .limit(20)
            )
        ).all()
    )
    feedback_requests = list(
        (
            await session.scalars(
                select(CoachFeedbackRequest)
                .where(
                    CoachFeedbackRequest.user_id == user_id,
                    CoachFeedbackRequest.status == CoachFeedbackStatus.RESPONDED,
                    CoachFeedbackRequest.coach_reply.is_not(None),
                    CoachFeedbackRequest.responded_at.is_not(None),
                )
                .order_by(CoachFeedbackRequest.responded_at.desc())
                .limit(20)
            )
        ).all()
    )

    activities: list[RecentActivitySchema] = []
    for r in workout_rows[:10]:
        val_round = round(float(r.value or 0))
        unit = r.unit or "minute"
        activities.append(
            RecentActivitySchema(
                id=f"workout-{r.id}",
                type="WORKOUT",
                description=f"Workout Session ({val_round} {unit})",
                timestamp=r.start_time,
            )
        )
    for ne in nutrition_today_entries[:10]:
        activities.append(
            RecentActivitySchema(
                id=f"nutrition-{ne.id}",
                type="NUTRITION",
                description=ne.raw_text or "Logged nutrition entry",
                timestamp=ne.consumed_at,
            )
        )
    for ci in check_ins[:10]:
        activities.append(
            RecentActivitySchema(
                id=f"checkin-{ci.id}",
                type="CHECK_IN",
                description=f"Daily check-in: {ci.participation_status.value}",
                timestamp=ci.created_at,
            )
        )
    for notif in coach_notifs[:10]:
        payload_dict = notif.payload if isinstance(notif.payload, dict) else {}
        msg = str(payload_dict.get("message") or "Coach feedback update")
        activities.append(
            RecentActivitySchema(
                id=f"coach-notif-{notif.id}",
                type="COACH_FEEDBACK",
                description=f"Coach Feedback: {msg}",
                timestamp=notif.dispatched_at_utc,
            )
        )
    today_activities = [a for a in activities if a.timestamp.replace(tzinfo=UTC) >= day_start]
    activities_sorted = sorted(today_activities, key=lambda a: a.timestamp, reverse=True)[:8]

    coach_feedback_items: list[DashboardCoachFeedbackSchema] = []
    for notif in coach_notifs:
        payload_dict = notif.payload if isinstance(notif.payload, dict) else {}
        topic = str(payload_dict.get("category") or "Coach Note")
        msg = str(payload_dict.get("message") or "")
        coach_feedback_items.append(
            DashboardCoachFeedbackSchema(
                id=f"notif-{notif.id}",
                topic=topic,
                coach_reply=msg,
                responded_at=notif.dispatched_at_utc,
            )
        )
    for req in feedback_requests:
        if req.coach_reply is not None and req.responded_at is not None:
            coach_feedback_items.append(
                DashboardCoachFeedbackSchema(
                    id=str(req.id),
                    topic=req.topic,
                    coach_reply=req.coach_reply,
                    responded_at=req.responded_at,
                )
            )
    coach_feedback_sorted = sorted(coach_feedback_items, key=lambda f: f.responded_at, reverse=True)[:10]

    return MemberDashboardResponse(
        progress_summary=ProgressSummarySchema(
            current_streak_days=streak_days,
            completion_rate=completion_rate,
            total_check_ins=total_check_ins,
        ),
        daily_tasks=[
            DailyTaskSchema(id="task-checkin", title="Daily Challenge Check-in", completed=today_check_in is not None),
            DailyTaskSchema(id="task-workout", title="Daily Workout Session", completed=has_workout_today),
            DailyTaskSchema(
                id="task-nutrition",
                title="Log Nutrition & Meals",
                completed=len(nutrition_today_entries) > 0,
            ),
        ],
        recent_activity=activities_sorted,
        coach_feedback=coach_feedback_sorted,
        workouts=DashboardWorkoutsSchema(
            sessions=len(workout_rows),
            total_minutes=total_workout_minutes,
            history=[
                HealthRecordHistoryItemSchema(
                    id=r.id,
                    user_id=r.user_id,
                    connection_id=r.connection_id,
                    sync_batch_id=r.sync_batch_id,
                    external_record_id=r.external_record_id,
                    type=r.type,
                    start_time=r.start_time,
                    end_time=r.end_time,
                    value=r.value,
                    unit=r.unit,
                    source_app=r.source_app,
                    metadata=r.metadata_json,
                    source_updated_at=r.source_updated_at,
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
                for r in workout_rows[:10]
            ],
        ),
        nutrition=DashboardNutritionSchema(
            calories=cal_sum,
            target_calories=target_calories,
            protein_g=_num_or_zero(prot_sum),
            target_protein_g=target_protein,
            carbs_g=_num_or_zero(carb_sum),
            target_carbs_g=target_carbs,
            fat_g=_num_or_zero(fat_sum),
            target_fat_g=target_fat,
            water_ml=int(water_sum or 0),
            target_water_ml=target_water,
            entries=len(nutrition_today_entries),
        ),
        check_in_status=CheckInStatusSchema(
            today_status=today_check_in.participation_status.value if today_check_in is not None else "PENDING",
            latest_check_in_date=latest_check_in.check_in_date if latest_check_in is not None else None,
        ),
    )


async def log_member_water(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    raw_amount_ml: float,
) -> LogWaterResponse:
    """Log water intake and atomically increment NutritionDailySummary.waterMl in one transaction."""
    if not math.isfinite(raw_amount_ml) or raw_amount_ml <= 0:
        raise AppError(400, "amountMl must be a positive number")
    amount_ml = round(raw_amount_ml)
    if amount_ml <= 0:
        raise AppError(400, "amountMl must be a positive number")

    now = utcnow()
    day_start = utc_day_start(now)
    day_end = day_start + timedelta(days=1)

    log_entry = WaterIntakeLog(
        user_id=user_id,
        amount_ml=amount_ml,
        logged_at=now,
        created_at=now,
        updated_at=now,
    )
    session.add(log_entry)
    await session.flush()

    summary_stmt = (
        pg_insert(NutritionDailySummary)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            date=now.astimezone(UTC).date(),
            water_ml=amount_ml,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[NutritionDailySummary.user_id, NutritionDailySummary.date],
            set_={
                "waterMl": NutritionDailySummary.water_ml + amount_ml,
                "updatedAt": now,
            },
        )
    )
    await session.execute(summary_stmt)
    await session.commit()

    total_today = await session.scalar(
        select(func.coalesce(func.sum(WaterIntakeLog.amount_ml), 0)).where(
            WaterIntakeLog.user_id == user_id,
            WaterIntakeLog.logged_at >= day_start,
            WaterIntakeLog.logged_at < day_end,
        )
    )

    return LogWaterResponse(
        success=True,
        logged=WaterLogEntrySchema(
            id=log_entry.id,
            user_id=log_entry.user_id,
            amount_ml=log_entry.amount_ml,
            logged_at=log_entry.logged_at,
            created_at=log_entry.created_at,
            updated_at=log_entry.updated_at,
        ),
        amount_added_ml=amount_ml,
        total_today_water_ml=int(total_today or 0),
    )


async def get_member_coach_feedback(session: AsyncSession, user_id: uuid.UUID) -> MemberCoachFeedbackResponse:
    """List coach feedback requests and dispatched COACH_FEEDBACK notifications for member."""
    feedback_rows = list(
        (
            await session.scalars(
                select(CoachFeedbackRequest)
                .where(CoachFeedbackRequest.user_id == user_id)
                .order_by(CoachFeedbackRequest.created_at.desc())
            )
        ).all()
    )
    notif_rows = list(
        (
            await session.scalars(
                select(NotificationDispatchLog)
                .where(_coach_feedback_notification_filter(user_id))  # type: ignore[arg-type]
                .order_by(NotificationDispatchLog.dispatched_at_utc.desc())
            )
        ).all()
    )

    return MemberCoachFeedbackResponse(
        total=len(feedback_rows),
        feedback=[
            CoachFeedbackItemSchema(
                id=row.id,
                user_id=row.user_id,
                product_id=row.product_id,
                purchase_id=row.purchase_id,
                topic=row.topic,
                context=row.context,
                preferred_outcome=row.preferred_outcome,
                status=row.status,
                coach_reply=row.coach_reply,
                responded_at=row.responded_at,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in feedback_rows
        ],
        notifications=[
            CoachNotificationItemSchema(
                id=n.id,
                user_id=n.user_id,
                type=n.type,
                status=n.status,
                channel=n.channel,
                scheduled_at_utc=n.scheduled_at_utc,
                dispatched_at_utc=n.dispatched_at_utc,
                dedupe_key=n.dedupe_key,
                payload=n.payload,
                reason=n.reason,
                created_at=n.created_at,
                updated_at=n.updated_at,
            )
            for n in notif_rows
        ],
    )
