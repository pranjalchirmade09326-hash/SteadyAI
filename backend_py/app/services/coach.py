from __future__ import annotations

import math
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.core.timeutil import current_streak, day_key
from app.models.challenge import ChallengeCheckIn, ChallengeParticipation
from app.models.enums import (
    CoachAssignmentStatus,
    CoachFeedbackStatus,
    DailyParticipationStatus,
    HealthRecordType,
    NotificationDeliveryStatus,
    NotificationType,
)
from app.models.health import HealthRecord
from app.models.notification import NotificationDispatchLog
from app.models.nutrition import NutritionEntry, UserNutritionGoal
from app.models.store import CoachFeedbackRequest
from app.models.user import CoachAssignment, User
from app.schemas.coach import (
    CoachEngagementSummarySchema,
    CoachFeedbackPostInactivityResponse,
    CoachFeedbackPostRequest,
    CoachFeedbackPostResponse,
    CoachMemberReportsResponse,
    CoachMemberSummarySchema,
    CoachMetricsResponse,
    CoachReportCheckInSchema,
    CoachReportHealthRecordSchema,
    CoachReportNutritionSchema,
    CoachReportWorkoutSchema,
    CoachReviewQueueItemSchema,
    CoachReviewQueueResponse,
    CoachRosterMemberSchema,
    CoachRosterResponse,
    UpdatedCoachFeedbackRequestSchema,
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


async def submit_coach_feedback(
    session: AsyncSession,
    *,
    coach_id: uuid.UUID,
    caller_role: str,
    payload: CoachFeedbackPostRequest,
) -> CoachFeedbackPostResponse | CoachFeedbackPostInactivityResponse:
    """Persist coach reply, optional calorie target adjustment, and notification in one transaction."""
    req_id_raw = (payload.feedback_request_id or "").strip()
    member_id_raw = (payload.member_id or "").strip()
    if not req_id_raw and not member_id_raw:
        raise AppError(400, "feedbackRequestId or memberId is required", "Must provide either feedbackRequestId or memberId")

    if payload.reply is not None and not payload.reply.strip():
        raise AppError(400, "Bad Request", "Reply cannot be empty")
    if payload.feedback_text is not None and not payload.feedback_text.strip():
        raise AppError(400, "Bad Request", "Feedback text cannot be empty")

    final_reply: str | None = None
    if payload.reply is not None and payload.reply.strip():
        final_reply = payload.reply.strip()
    elif payload.feedback_text is not None and payload.feedback_text.strip():
        final_reply = payload.feedback_text.strip()

    feedback_req: CoachFeedbackRequest | None = None
    target_member_id: uuid.UUID | None = None

    if req_id_raw.startswith("inactivity-risk-"):
        suffix = req_id_raw[len("inactivity-risk-") :]
        try:
            target_member_id = uuid.UUID(suffix)
        except ValueError as exc:
            raise AppError(404, "Not Found", "Feedback request not found") from exc
    elif req_id_raw:
        try:
            req_uuid = uuid.UUID(req_id_raw)
        except ValueError as exc:
            raise AppError(404, "Not Found", "Feedback request not found") from exc
        feedback_req = await session.scalar(
            select(CoachFeedbackRequest).where(CoachFeedbackRequest.id == req_uuid).limit(1)
        )
        if feedback_req is None:
            raise AppError(404, "Not Found", "Feedback request not found")
        target_member_id = feedback_req.user_id

    if target_member_id is None:
        try:
            target_member_id = uuid.UUID(member_id_raw)
        except ValueError as exc:
            raise AppError(400, "Bad Request", "Invalid memberId") from exc

    if caller_role != "ADMIN":
        assigned = await session.scalar(
            select(CoachAssignment.id)
            .where(
                CoachAssignment.coach_id == coach_id,
                CoachAssignment.member_id == target_member_id,
                CoachAssignment.status == CoachAssignmentStatus.ACTIVE,
            )
            .limit(1)
        )
        if assigned is None:
            raise AppError(403, "Forbidden", "Member not assigned to this coach")

    member = await session.scalar(select(User).where(User.id == target_member_id).limit(1))
    if member is None:
        raise AppError(404, "Not Found", "Member not found")

    now = timeutil.utc_now()

    if feedback_req is not None:
        feedback_req.status = CoachFeedbackStatus.RESPONDED
        if final_reply is not None:
            feedback_req.coach_reply = final_reply
        feedback_req.responded_at = now
        feedback_req.updated_at = now

    calorie_adjustment = payload.calorie_adjustment_kcal
    if calorie_adjustment is not None and not math.isfinite(calorie_adjustment):
        raise AppError(400, "Bad Request", "calorieAdjustmentKcal must be a finite number")

    if calorie_adjustment is not None and calorie_adjustment != 0:
        goal = await session.scalar(
            select(UserNutritionGoal).where(UserNutritionGoal.user_id == target_member_id).limit(1)
        )
        base_target = goal.daily_calorie_target if goal is not None else 2000
        adjusted = max(1000, min(6000, math.floor(base_target + calorie_adjustment + 0.5)))
        if goal is not None:
            goal.daily_calorie_target = adjusted
            goal.updated_at = now
        else:
            session.add(
                UserNutritionGoal(
                    id=uuid.uuid4(),
                    user_id=target_member_id,
                    daily_calorie_target=adjusted,
                )
            )

    dedupe_ms = int(now.timestamp() * 1000)
    dedupe_suffix = secrets.token_hex(4)
    resolved_category = (
        payload.category.strip()
        if isinstance(payload.category, str) and payload.category.strip()
        else (derive_review_category(feedback_req.topic) if feedback_req is not None else "MISSED_LOGS")
    )
    notification_payload: dict[str, object] = {
        "type": "COACH_FEEDBACK",
        "category": resolved_category,
        "message": final_reply or "Coach updated your daily nutrition targets.",
        "coachId": str(coach_id),
        "feedbackRequestId": str(feedback_req.id) if feedback_req is not None else (req_id_raw or None),
        "replyPreview": final_reply[:160] if final_reply is not None else None,
        "calorieAdjustmentKcal": _num_or_int(calorie_adjustment) if calorie_adjustment else 0,
    }
    session.add(
        NotificationDispatchLog(
            id=uuid.uuid4(),
            user_id=target_member_id,
            type=NotificationType.COACH_FEEDBACK,
            status=NotificationDeliveryStatus.SENT,
            channel="IN_APP",
            scheduled_at_utc=now,
            dispatched_at_utc=now,
            dedupe_key=f"coach-feedback-{coach_id}-{target_member_id}-{dedupe_ms}-{dedupe_suffix}",
            payload=notification_payload,
        )
    )

    await session.commit()
    if feedback_req is not None:
        await session.refresh(feedback_req)
        updated_schema = UpdatedCoachFeedbackRequestSchema(
            id=str(feedback_req.id),
            user_id=str(feedback_req.user_id),
            product_id=str(feedback_req.product_id),
            purchase_id=str(feedback_req.purchase_id) if feedback_req.purchase_id is not None else None,
            topic=feedback_req.topic,
            context=feedback_req.context,
            preferred_outcome=feedback_req.preferred_outcome,
            status=feedback_req.status.value,
            coach_reply=feedback_req.coach_reply,
            responded_at=feedback_req.responded_at,
            created_at=feedback_req.created_at,
            updated_at=feedback_req.updated_at,
        )
        return CoachFeedbackPostResponse(
            success=True,
            message="Feedback dispatched successfully",
            updated_request=updated_schema,
            notification_dispatched=True,
        )

    return CoachFeedbackPostInactivityResponse(
        success=True,
        message="Member feedback saved successfully",
        notification_dispatched=True,
    )


def _clamp_reports_limit(limit: int | None) -> int:
    if limit is None:
        return 200
    return max(1, min(limit, 500))


def _parse_from_date(raw_from: str | None, *, default_from: datetime) -> datetime:
    if raw_from is None or not raw_from.strip():
        return default_from
    cleaned = raw_from.strip()
    try:
        if len(cleaned) == 10 and cleaned[4] == "-" and cleaned[7] == "-":
            parsed_d = date.fromisoformat(cleaned)
            return datetime(parsed_d.year, parsed_d.month, parsed_d.day, tzinfo=UTC)
        parsed_dt = datetime.fromisoformat(cleaned)
        if parsed_dt.tzinfo is None:
            return parsed_dt.replace(tzinfo=UTC)
        return parsed_dt.astimezone(UTC)
    except ValueError as exc:
        raise AppError(400, "Bad Request", "Invalid 'from' date parameter") from exc


def _to_json_num(val: object) -> int | float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
    else:
        try:
            fval = float(str(val))
        except (TypeError, ValueError):
            return None
    if not math.isfinite(fval):
        return None
    return int(fval) if fval.is_integer() else fval


async def get_coach_metrics(
    session: AsyncSession,
    *,
    coach_id: uuid.UUID,
) -> CoachMetricsResponse:
    """Compute portfolio KPI metrics across active coach assignments."""
    now = timeutil.utc_now()
    assigned = await _load_assigned_members(session, coach_id)
    if not assigned:
        return CoachMetricsResponse(
            total_clients=0,
            active_clients=0,
            adherence_rate=1,
            pending_reviews=0,
            new_clients_this_week=0,
            ai_risk_alerts=0,
        )

    member_ids = [member.id for _, member in assigned]
    seven_days_ago = now - timedelta(days=7)
    today_start = timeutil.utc_day_start(now)
    yesterday_start = today_start - timedelta(days=1)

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

    total_clients = len(assigned)
    active_clients = 0
    new_clients_this_week = 0
    total_all_check_ins = 0
    total_completed_check_ins = 0
    ai_risk_alerts = 0

    for assignment, member in assigned:
        assigned_at_utc = (
            assignment.assigned_at.replace(tzinfo=UTC)
            if assignment.assigned_at.tzinfo is None
            else assignment.assigned_at.astimezone(UTC)
        )
        if assigned_at_utc >= seven_days_ago:
            new_clients_this_week += 1

        check_ins = await _load_member_check_ins(session, member.id)
        if any(
            (
                ci.check_in_date.replace(tzinfo=UTC)
                if ci.check_in_date.tzinfo is None
                else ci.check_in_date.astimezone(UTC)
            )
            >= seven_days_ago
            for ci in check_ins
        ):
            active_clients += 1

        completed = [c for c in check_ins if c.participation_status == DailyParticipationStatus.COMPLETED]
        total_all_check_ins += len(check_ins)
        total_completed_check_ins += len(completed)

        if pending_counts.get(member.id, 0) == 0 and check_ins:
            adherence_rate = len(completed) / len(check_ins)
            latest = check_ins[0]
            latest_day = timeutil.utc_day_start(latest.check_in_date)
            missed_recently = latest_day != today_start and latest_day != yesterday_start
            is_skipped = latest.participation_status == DailyParticipationStatus.SKIPPED
            if missed_recently or is_skipped or adherence_rate < 0.7:
                ai_risk_alerts += 1

    portfolio_adherence: int | float = (
        _num_or_int(round(total_completed_check_ins / total_all_check_ins, 4))
        if total_all_check_ins > 0
        else 1
    )

    return CoachMetricsResponse(
        total_clients=total_clients,
        active_clients=active_clients,
        adherence_rate=portfolio_adherence,
        pending_reviews=sum(pending_counts.values()),
        new_clients_this_week=new_clients_this_week,
        ai_risk_alerts=ai_risk_alerts,
    )


async def get_coach_member_reports(
    session: AsyncSession,
    *,
    member_id: str,
    limit: int | None = None,
    from_date: str | None = None,
) -> CoachMemberReportsResponse:
    """Return bounded historical health, workout, nutrition, check-in, and engagement summary for an assigned member."""
    try:
        member_uuid = uuid.UUID(member_id)
    except ValueError as exc:
        raise AppError(404, "Not Found", "Member not found") from exc

    member = await session.scalar(select(User).where(User.id == member_uuid).limit(1))
    if member is None:
        raise AppError(404, "Not Found", "Member not found")

    now = timeutil.utc_now()
    bounded_limit = _clamp_reports_limit(limit)
    window_from = _parse_from_date(from_date, default_from=now - timedelta(days=90))

    health_rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(HealthRecord.user_id == member_uuid, HealthRecord.start_time >= window_from)
                .order_by(HealthRecord.start_time.desc())
                .limit(bounded_limit)
            )
        ).all()
    )

    workout_rows = [row for row in health_rows if row.type == HealthRecordType.WORKOUT]
    workout_history: list[CoachReportWorkoutSchema] = []
    for row in workout_rows:
        meta: Any = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        meta_dur = _to_json_num(meta.get("totalDurationMinutes")) if isinstance(meta, dict) else None
        if meta_dur is not None and meta_dur > 0:
            duration_minutes = round(meta_dur)
        elif row.value is not None and float(row.value) > 0:
            duration_minutes = round(float(row.value))
        else:
            duration_minutes = 45
        workout_history.append(
            CoachReportWorkoutSchema(
                id=str(row.id),
                duration_minutes=duration_minutes,
                start_time=row.start_time,
                end_time=row.end_time,
                metadata=row.metadata_json,
            )
        )

    health_records_out = [
        CoachReportHealthRecordSchema(
            id=str(row.id),
            user_id=str(row.user_id),
            connection_id=str(row.connection_id),
            sync_batch_id=str(row.sync_batch_id) if row.sync_batch_id is not None else None,
            external_record_id=row.external_record_id,
            type=row.type.value,
            value=_to_json_num(row.value),
            unit=row.unit,
            source_app=row.source_app,
            source_updated_at=row.source_updated_at,
            start_time=row.start_time,
            end_time=row.end_time,
            metadata=row.metadata_json,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in health_rows
    ]

    nutrition_rows = list(
        (
            await session.scalars(
                select(NutritionEntry)
                .where(NutritionEntry.user_id == member_uuid, NutritionEntry.consumed_at >= window_from)
                .order_by(NutritionEntry.consumed_at.desc())
                .limit(bounded_limit)
            )
        ).all()
    )
    nutrition_overview = [
        CoachReportNutritionSchema(
            id=str(entry.id),
            total_calories=int(entry.total_calories or 0),
            total_protein_g=_to_json_num(entry.total_protein_g) or 0,
            total_carbs_g=_to_json_num(entry.total_carbs_g) or 0,
            total_fat_g=_to_json_num(entry.total_fat_g) or 0,
            consumed_at=entry.consumed_at,
            raw_text=entry.raw_text,
        )
        for entry in nutrition_rows
    ]

    all_check_ins = await _load_member_check_ins(session, member_uuid)
    completed_check_ins = [c for c in all_check_ins if c.participation_status == DailyParticipationStatus.COMPLETED]
    streak_days = current_streak({day_key(c.check_in_date) for c in completed_check_ins}, now=now)
    adherence_rate: int | float = (
        _num_or_int(round(len(completed_check_ins) / len(all_check_ins), 4)) if all_check_ins else 1
    )

    bounded_check_ins = [
        c
        for c in all_check_ins
        if (
            c.check_in_date.replace(tzinfo=UTC)
            if c.check_in_date.tzinfo is None
            else c.check_in_date.astimezone(UTC)
        )
        >= window_from
    ][:bounded_limit]
    check_in_history = [
        CoachReportCheckInSchema(
            id=str(ci.id),
            challenge_id=str(ci.challenge_id),
            participation_id=str(ci.participation_id),
            check_in_date=ci.check_in_date,
            participation_status=ci.participation_status.value,
            created_at=ci.created_at,
            updated_at=ci.updated_at,
            completed_task_ids=list(ci.completed_task_ids),
            note=ci.note,
        )
        for ci in bounded_check_ins
    ]

    display_name = member.display_name or member.username or member.email
    return CoachMemberReportsResponse(
        member=CoachMemberSummarySchema(
            id=str(member.id),
            name=display_name,
            email=member.email,
            primary_goal=member.primary_goal,
        ),
        health_records=health_records_out,
        workout_history=workout_history,
        nutrition_overview=nutrition_overview,
        check_in_history=check_in_history,
        engagement_summary=CoachEngagementSummarySchema(
            streak_days=streak_days,
            total_check_ins=len(completed_check_ins),
            adherence_rate=adherence_rate,
        ),
    )
