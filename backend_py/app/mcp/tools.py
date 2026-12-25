from __future__ import annotations

import datetime as dt
import json
import math
import re
import secrets
import string
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.config import Settings
from app.mcp.oauth import get_active_user
from app.models.enums import HealthRecordType
from app.models.health import HealthRecord
from app.models.nutrition import NutritionEntry
from app.schemas.nutrition import IngestNutritionRequest
from app.schemas.workouts import UpdateWorkoutPreferencesRequest, WorkoutSessionSummaryRequest
from app.services.agent_chat import generate_agent_chat_reply
from app.services.community import create_community_post
from app.services.educator import generate_educator_lesson, generate_myth_correction
from app.services.exercise_media import attach_exercise_media
from app.services.llm.client import create_llm_client_for_user
from app.services.mcp_user_summary import generate_mcp_user_summary
from app.services.nutrition import ingest_nutrition_entry
from app.services.nutrition_ai import estimate_nutrition
from app.services.workouts import (
    get_workout_preferences,
    log_workout_session_summary,
    update_workout_preferences,
)

MCP_DIR = Path(__file__).resolve().parent
WIDGETS_DIR = MCP_DIR / "widgets"

SERVER_INFO: dict[str, str] = {
    "name": "steadyai-mcp",
    "version": "1.0.0",
}

AGENT_WIDGET_TEMPLATE_URI = "ui://widget/steadyai-agent-card.html"
EDUCATOR_WIDGET_TEMPLATE_URI = "ui://widget/steadyai-educator-card.html"
SUMMARY_WIDGET_TEMPLATE_URI = "ui://widget/steadyai-summary-card.html"
WORKOUT_WIDGET_TEMPLATE_URI = "ui://widget/steadyai-workout-card.html"
NUTRITION_WIDGET_TEMPLATE_URI = "ui://widget/steadyai-nutrition-card-v3.html"

_CATALOG_RAW: dict[str, Any] = json.loads((MCP_DIR / "catalog.json").read_text(encoding="utf-8"))
TOOLS: list[dict[str, Any]] = list(_CATALOG_RAW["tools"])
WIDGET_RESOURCES: list[dict[str, Any]] = list(_CATALOG_RAW["resources"])

WIDGET_HTML_BY_URI: dict[str, str] = {
    AGENT_WIDGET_TEMPLATE_URI: (WIDGETS_DIR / "agent.html").read_bytes().decode("utf-8"),
    EDUCATOR_WIDGET_TEMPLATE_URI: (WIDGETS_DIR / "educator.html").read_bytes().decode("utf-8"),
    SUMMARY_WIDGET_TEMPLATE_URI: (WIDGETS_DIR / "summary.html").read_bytes().decode("utf-8"),
    WORKOUT_WIDGET_TEMPLATE_URI: (WIDGETS_DIR / "workout.html").read_bytes().decode("utf-8"),
    NUTRITION_WIDGET_TEMPLATE_URI: (WIDGETS_DIR / "nutrition.html").read_bytes().decode("utf-8"),
}

WIDGET_DESCRIPTION_BY_URI: dict[str, str] = {
    SUMMARY_WIDGET_TEMPLATE_URI: "Compact user summary card with key challenge, community, and purchase metrics.",
    NUTRITION_WIDGET_TEMPLATE_URI: (
        "Interactive nutrition coaching card with macro totals, quick adjustment actions, and meal logging."
    ),
    WORKOUT_WIDGET_TEMPLATE_URI: (
        "Personalized workout card showing today's exercises, demo links, and quick modify actions."
    ),
    EDUCATOR_WIDGET_TEMPLATE_URI: "Interactive educator card with citations and clarification action.",
    AGENT_WIDGET_TEMPLATE_URI: (
        "Interactive SteadyAI coaching card with quick follow-up actions and fullscreen expansion."
    ),
}

_ALLOWED_AGENT_TYPES = frozenset({"MEAL_PLANNER", "HABIT_COACH", "COMMUNITY_GUIDE"})
_ALLOWED_FEEDBACK = frozenset({"TOO_EASY", "JUST_RIGHT", "TOO_HARD"})
_ALLOWED_IMPACT = frozenset({"LOW", "MEDIUM", "HIGH"})
_ALLOWED_EQUIPMENT = frozenset({"NONE", "HOME", "GYM"})
_ALLOWED_NUTRITION_ACTIONS = frozenset({"DEFAULT", "LIGHTER", "HIGH_PROTEIN", "BALANCED", "SWAP_CARB"})
_WIDGET_SOURCE_APPS = ("steadyai-mcp-workout-widget", "steadyai-workout-widget")
_BASE36 = string.digits + string.ascii_lowercase


class McpToolError(Exception):
    """Domain error returned as JSON-RPC -32000 error payload."""


@dataclass(frozen=True, slots=True)
class McpAuthContext:
    mode: Literal["service-key", "user-token"]
    user_id: str | None
    user_email: str | None = None


def _iso_now() -> str:
    return timeutil.utc_now().astimezone(dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _random_id(prefix: str) -> str:
    suffix = "".join(secrets.choice(_BASE36) for _ in range(8))
    return f"{prefix}-{suffix}"


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    return fval if math.isfinite(fval) else None


def _round_js(value: float) -> int:
    return math.floor(value + 0.5)


def _enforce_no_foreign_user_arg(args: dict[str, Any], auth_context: McpAuthContext) -> None:
    """Ensure tool callers can never select or spoof another user via tool arguments."""
    raw_arg_uid = args.get("userId")
    if raw_arg_uid is None or raw_arg_uid == "":
        return
    if not isinstance(raw_arg_uid, str):
        raise McpToolError("userId argument must match authenticated user")
    arg_uid = raw_arg_uid.strip()
    if not arg_uid:
        return
    if auth_context.mode == "service-key":
        raise McpToolError("userId must not be supplied in tool arguments")
    if not auth_context.user_id or arg_uid != auth_context.user_id:
        raise McpToolError("userId argument does not match authenticated user")


async def _resolve_authenticated_user(
    session: AsyncSession,
    auth_context: McpAuthContext,
) -> tuple[str | None, str]:
    """Resolve active non-deactivated user strictly from token (or service-key header hint)."""
    if not auth_context.user_id:
        return None, "none"
    user = await get_active_user(session, auth_context.user_id)
    if user is None:
        return None, "none"
    return str(user.id), "authenticated-token"


def _build_workout_plan(
    prompt: str,
    current_plan: dict[str, Any] | None = None,
    adjustment: str = "neutral",
) -> dict[str, Any]:
    normalized = prompt.lower()
    knee_friendly = bool(re.search(r"knee|no-impact|low impact", normalized))
    harder = bool(re.search(r"harder|advanced|intense", normalized)) or adjustment == "harder"
    easier = bool(re.search(r"easy|easier|beginner|recover", normalized)) or knee_friendly or adjustment == "easier"

    exercises: list[dict[str, Any]] = [
        {
            "name": "March in Place" if knee_friendly else "Jumping Jacks",
            "durationMin": 3 if easier else 4,
            "reps": "Move at a steady pace" if easier else "Complete 60 total reps",
            "note": "Warm-up to raise heart rate and prep joints.",
        },
        {
            "name": "Bodyweight Box Squat" if knee_friendly else "Bodyweight Squat",
            "durationMin": 4,
            "reps": "4 sets of 15 reps" if harder else ("3 sets of 10 reps" if easier else "3 sets of 12 reps"),
            "note": "Keep chest upright and push through heels.",
        },
        {
            "name": "Push-Up + Shoulder Tap" if harder else "Push-Up",
            "durationMin": 4,
            "reps": "4 sets of 10 reps" if harder else ("3 sets of 6 reps" if easier else "3 sets of 8 reps"),
            "note": "Use incline push-ups if needed.",
        },
        {
            "name": "Glute Bridge" if knee_friendly else "Reverse Lunge",
            "durationMin": 4,
            "reps": (
                "3 sets of 14 reps per side"
                if harder
                else ("3 sets of 8 reps per side" if easier else "3 sets of 10 reps per side")
            ),
            "note": (
                "Drive through heels and squeeze glutes."
                if knee_friendly
                else "Keep front knee stable over mid-foot."
            ),
        },
        {
            "name": "Forearm Plank",
            "durationMin": 3 if easier else 4,
            "reps": "4 sets of 45 seconds" if harder else ("3 sets of 20 seconds" if easier else "3 sets of 30 seconds"),
            "note": "Brace core and keep hips level.",
        },
    ]
    if harder:
        exercises.append(
            {
                "name": "Finisher: Mountain Climbers",
                "durationMin": 3,
                "reps": "3 rounds of 30 seconds",
                "note": "Optional finisher for extra conditioning.",
            }
        )
    estimated_total = sum(int(item["durationMin"]) for item in exercises)
    focus = "Strength + conditioning" if harder else ("Low-impact consistency" if easier else "Full-body consistency")
    prefix = "updated-plan" if (current_plan and current_plan.get("planId")) else "plan"
    return {
        "planId": _random_id(prefix),
        "title": "Today's Personalized Workout",
        "focus": focus,
        "estimatedTotalMin": estimated_total,
        "exercises": exercises,
    }


def _apply_workout_preferences(plan: dict[str, Any], prefs: dict[str, Any] | None) -> dict[str, Any]:
    if not prefs:
        return plan
    cloned_exercises = [dict(ex) for ex in plan["exercises"]]
    cloned: dict[str, Any] = {**plan, "exercises": cloned_exercises}
    desired = _as_finite_float(prefs.get("preferredDurationMinutes"))
    impact = prefs.get("preferredImpact")
    equipment = prefs.get("equipment")

    if desired and cloned["estimatedTotalMin"] > 0:
        ratio = max(0.6, min(1.6, desired / float(cloned["estimatedTotalMin"])))
        for ex in cloned_exercises:
            ex["durationMin"] = max(2, _round_js(float(ex["durationMin"]) * ratio))
        cloned["estimatedTotalMin"] = sum(int(ex["durationMin"]) for ex in cloned_exercises)

    if impact == "LOW":
        cloned["focus"] = "Low-impact consistency"
        for ex in cloned_exercises:
            if "jump" in str(ex.get("name", "")).lower():
                ex["name"] = re.sub(r"Jumping Jacks", "March in Place", str(ex["name"]), flags=re.IGNORECASE)
                ex["note"] = "Adjusted for lower impact."

    if equipment == "NONE":
        for ex in cloned_exercises:
            ex["note"] = f"{ex['note']} No equipment required."
    elif equipment == "GYM":
        for ex in cloned_exercises:
            ex["note"] = f"{ex['note']} Optional gym variation available."
    return cloned


def _build_weekly_insight(history: dict[str, Any] | None) -> dict[str, str]:
    if not history or history.get("sessions", 0) == 0:
        return {
            "headline": "No workout history yet this week.",
            "suggestion": "Complete one short session today and save it to start your weekly trend.",
        }
    sessions = int(history["sessions"])
    rate = float(history["avgCompletionRate"])
    rate_pct = _round_js(rate * 100.0)
    mins = _round_js(float(history["avgDurationMinutes"]))
    last_fb = history.get("lastFeedback")
    if last_fb == "TOO_HARD":
        hint = "you flagged recent training as too hard"
    elif last_fb == "TOO_EASY":
        hint = "you flagged recent training as too easy"
    else:
        hint = "your recent feedback is balanced"

    headline = f"Weekly trend: {sessions} sessions, {rate_pct}% average completion, {mins} min average duration."
    suggestion = "Keep the current routine and focus on consistency through the week."
    if rate < 0.6 or last_fb == "TOO_HARD":
        suggestion = f"Dial intensity down slightly since {hint}. Keep sessions shorter and prioritize completion streaks."
    elif rate > 0.9 or last_fb == "TOO_EASY":
        suggestion = (
            f"Add one progression block since {hint}. Increase one exercise challenge while keeping form strict."
        )
    streak = int(history.get("streakDays", 0))
    if streak >= 3:
        suggestion = f"Strong {streak}-day streak. {suggestion}"
    return {"headline": headline, "suggestion": suggestion}


def _build_checkin_draft(
    *,
    total_duration_minutes: int,
    completed_exercises: int,
    total_exercises: int,
    feedback: str | None,
    weekly_insight: dict[str, str] | None,
) -> str:
    completion_rate = _round_js((completed_exercises / total_exercises) * 100.0) if total_exercises > 0 else 0
    if feedback == "TOO_EASY":
        fb_text = "The session felt easier than expected."
    elif feedback == "TOO_HARD":
        fb_text = "The session felt challenging and I need a lighter progression."
    else:
        fb_text = "The session felt about right."
    insight_line = f"Weekly insight: {weekly_insight['headline']}" if weekly_insight else ""
    parts = [
        (
            f"Workout CHECK_IN: Completed {completed_exercises}/{total_exercises} exercises "
            f"in {total_duration_minutes} minutes ({completion_rate}% completion)."
        ),
        fb_text,
        insight_line,
        "Next step: I will show up for the next session and keep building consistency.",
    ]
    return " ".join(p for p in parts if p)


def _build_nutrition_tips(action: str, totals: dict[str, float]) -> list[str]:
    tips: list[str] = []
    if action == "LIGHTER":
        tips.append("Reduce dense sauces/oils first to cut calories without shrinking volume.")
        tips.append("Keep protein portion steady and replace part of starch with vegetables.")
    elif action == "HIGH_PROTEIN":
        tips.append("Add a lean protein side (Greek yogurt, tofu, chicken, fish, legumes).")
        tips.append("Target +20g protein while keeping calories similar by trimming refined carbs/fats.")
    elif action == "BALANCED":
        tips.append("Use a balanced plate: half vegetables, quarter protein, quarter carbs.")
        tips.append("Pair carbs with protein/fat to improve satiety and glucose response.")
    elif action == "SWAP_CARB":
        tips.append("Swap refined carbs for higher-fiber alternatives (brown rice, quinoa, beans, potatoes).")
        tips.append("Keep portion similar at first, then adjust based on hunger and goals.")
    else:
        tips.append("Start with consistency: one sustainable meal improvement beats perfect plans.")
        tips.append("Log portions for 3 days to identify easy wins for calories and protein.")

    if totals["proteinG"] < 20:
        tips.append("Protein looks low for this meal; consider adding a protein anchor.")
    if totals["calories"] > 800:
        tips.append("Calories are on the higher side; portioning energy-dense items can help.")
    return tips[:4]


async def _get_latest_workout_session_insight(
    session: AsyncSession,
    user_uuid: uuid.UUID,
) -> dict[str, Any] | None:
    rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(
                    HealthRecord.user_id == user_uuid,
                    HealthRecord.type == HealthRecordType.WORKOUT,
                    HealthRecord.source_app.in_(_WIDGET_SOURCE_APPS),
                )
                .order_by(HealthRecord.end_time.desc())
                .limit(10)
            )
        ).all()
    )
    for row in rows:
        meta = _as_dict(row.metadata_json)
        if meta.get("metric") != "workout_session":
            continue
        completed = _as_finite_float(meta.get("completedExercises")) or 0.0
        total = max(1.0, _as_finite_float(meta.get("totalExercises")) or 0.0)
        fb = meta.get("feedback")
        end_dt = row.end_time or timeutil.utc_now().replace(tzinfo=None)
        end_iso = end_dt.replace(tzinfo=dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return {
            "sessionId": str(row.external_record_id).removeprefix("workout-session:"),
            "completedExercises": completed,
            "totalExercises": total,
            "completionRate": round(completed / total, 4),
            "totalDurationMinutes": float(row.value or 0),
            "feedback": fb if fb in _ALLOWED_FEEDBACK else None,
            "completedAt": end_iso,
        }
    return None


async def _get_mcp_workout_history_summary(
    session: AsyncSession,
    user_uuid: uuid.UUID,
    window_days: int = 7,
) -> dict[str, Any]:
    now = timeutil.utc_now()
    cutoff = (now - dt.timedelta(days=max(1, window_days))).replace(tzinfo=None)
    rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(
                    HealthRecord.user_id == user_uuid,
                    HealthRecord.type == HealthRecordType.WORKOUT,
                    HealthRecord.source_app.in_(_WIDGET_SOURCE_APPS),
                    HealthRecord.end_time >= cutoff,
                )
                .order_by(HealthRecord.end_time.desc())
            )
        ).all()
    )
    parsed: list[tuple[float, float, float, str | None, str]] = []
    for row in rows:
        meta = _as_dict(row.metadata_json)
        if meta.get("metric") != "workout_session":
            continue
        completed = max(0.0, _as_finite_float(meta.get("completedExercises")) or 0.0)
        total = max(1.0, _as_finite_float(meta.get("totalExercises")) or 0.0)
        duration = max(0.0, float(row.value or 0))
        fb = meta.get("feedback")
        fb_clean = str(fb) if fb in _ALLOWED_FEEDBACK else None
        end_dt = row.end_time or now.replace(tzinfo=None)
        parsed.append((completed, total, duration, fb_clean, timeutil.day_key(end_dt)))

    if not parsed:
        return {
            "sessions": 0,
            "avgCompletionRate": 0,
            "avgDurationMinutes": 0,
            "streakDays": 0,
            "lastFeedback": None,
        }
    avg_comp = round(sum(c / t for c, t, _, _, _ in parsed) / len(parsed), 4)
    avg_dur = round(sum(d for _, _, d, _, _ in parsed) / len(parsed), 2)
    streak = timeutil.current_streak({dk for _, _, _, _, dk in parsed}, now=now)
    return {
        "sessions": len(parsed),
        "avgCompletionRate": avg_comp,
        "avgDurationMinutes": avg_dur,
        "streakDays": streak,
        "lastFeedback": parsed[0][3],
    }


async def _get_nutrition_summary_today(session: AsyncSession, user_uuid: uuid.UUID) -> dict[str, Any]:
    day_start = timeutil.utc_day_start().replace(tzinfo=None)
    rows = list(
        (
            await session.scalars(
                select(NutritionEntry).where(
                    NutritionEntry.user_id == user_uuid,
                    NutritionEntry.consumed_at >= day_start,
                )
            )
        ).all()
    )
    calories = 0.0
    protein_g = 0.0
    carbs_g = 0.0
    fat_g = 0.0
    for row in rows:
        calories += float(row.total_calories or 0)
        protein_g += float(row.total_protein_g or 0)
        carbs_g += float(row.total_carbs_g or 0)
        fat_g += float(row.total_fat_g or 0)
    return {
        "calories": calories,
        "proteinG": protein_g,
        "carbsG": carbs_g,
        "fatG": fat_g,
        "entries": len(rows),
    }


async def handle_tool_call(
    params: Any,
    *,
    auth_context: McpAuthContext,
    db: AsyncSession,
    settings: Settings,
    http_client: httpx.AsyncClient | None,
) -> dict[str, Any]:
    """Dispatch an MCP tools/call request using token-bound identity exclusively."""
    payload = _as_dict(params)
    name = payload.get("name")
    args = _as_dict(payload.get("arguments"))

    if not isinstance(name, str) or not name:
        raise McpToolError("Tool name is required")

    _enforce_no_foreign_user_arg(args, auth_context)

    if name == "steadyai.get_user_summary":
        profile = args.get("profile")
        if not isinstance(profile, dict):
            raise McpToolError("profile is required")
        prof_uid = profile.get("userId")
        if auth_context.mode == "user-token":
            if not auth_context.user_id or (isinstance(prof_uid, str) and prof_uid.strip() != auth_context.user_id):
                raise McpToolError("profile.userId does not match authenticated user")
            profile_bound = {**profile, "userId": auth_context.user_id}
        elif auth_context.user_id:
            if isinstance(prof_uid, str) and prof_uid.strip() and prof_uid.strip() != auth_context.user_id:
                raise McpToolError("profile.userId does not match authenticated user")
            profile_bound = {**profile, "userId": auth_context.user_id}
        else:
            raise McpToolError("No user context found. Authenticate to build user summary.")

        summary_input: dict[str, Any] = {"profile": profile_bound}
        for key in ("challengeActivity", "communityEngagement", "purchaseHistory"):
            if isinstance(args.get(key), dict):
                summary_input[key] = args[key]
        summary = generate_mcp_user_summary(summary_input)
        return {
            "text": f"Generated MCP user summary for user {summary['userId']}.",
            "data": summary,
            "meta": {
                "openai/outputTemplate": SUMMARY_WIDGET_TEMPLATE_URI,
                "ui": {"resourceUri": SUMMARY_WIDGET_TEMPLATE_URI},
                "generatedAt": _iso_now(),
            },
        }

    if name == "steadyai.ask_agent":
        agent_type = args.get("agentType") or args.get("agentId")
        prompt = args.get("prompt")
        if not isinstance(agent_type, str) or agent_type not in _ALLOWED_AGENT_TYPES:
            raise McpToolError("agentType must be one of MEAL_PLANNER, HABIT_COACH, COMMUNITY_GUIDE")
        if not isinstance(prompt, str) or not prompt.strip():
            raise McpToolError("prompt is required")
        llm_client = await create_llm_client_for_user(
            db,
            user_id=auth_context.user_id,
            settings=settings,
            http_client=http_client,
        )
        result = await generate_agent_chat_reply(
            agent_type=agent_type,
            prompt=prompt,
            llm_client=llm_client,
        )
        return {
            "text": str(result["text"]),
            "data": result,
            "meta": {
                "openai/outputTemplate": AGENT_WIDGET_TEMPLATE_URI,
                "ui": {"resourceUri": AGENT_WIDGET_TEMPLATE_URI},
                "starterActions": ["Make simpler", "7-day version"],
                "generatedAt": _iso_now(),
            },
        }

    if name == "steadyai.educator_help":
        user_q = args["userQuestion"].strip() if isinstance(args.get("userQuestion"), str) else ""
        thread_ctx = (
            args["threadContext"].strip()
            if isinstance(args.get("threadContext"), str) and args["threadContext"].strip()
            else None
        )
        post_txt = args["communityPostText"].strip() if isinstance(args.get("communityPostText"), str) else ""
        if not user_q and not post_txt:
            raise McpToolError("Either userQuestion or communityPostText is required")
        llm_client = await create_llm_client_for_user(
            db,
            user_id=auth_context.user_id,
            settings=settings,
            http_client=http_client,
        )
        if post_txt:
            myth = await generate_myth_correction(
                community_post_text=post_txt,
                thread_context=thread_ctx,
                llm_client=llm_client,
            )
            return {
                "text": str(myth["suggestedCorrection"]),
                "data": {"mode": "myth-correction", **myth},
                "meta": {
                    "openai/outputTemplate": EDUCATOR_WIDGET_TEMPLATE_URI,
                    "ui": {"resourceUri": EDUCATOR_WIDGET_TEMPLATE_URI},
                    "generatedAt": _iso_now(),
                },
            }
        lesson = await generate_educator_lesson(
            user_question=user_q,
            thread_context=thread_ctx,
            llm_client=llm_client,
        )
        return {
            "text": str(lesson["lesson"]),
            "data": {"mode": "lesson", **lesson},
            "meta": {
                "openai/outputTemplate": EDUCATOR_WIDGET_TEMPLATE_URI,
                "ui": {"resourceUri": EDUCATOR_WIDGET_TEMPLATE_URI},
                "generatedAt": _iso_now(),
            },
        }

    if name == "steadyai.workout_coach":
        prompt = args["prompt"].strip() if isinstance(args.get("prompt"), str) else ""
        if not prompt:
            raise McpToolError("prompt is required")
        resolved_uid, source = await _resolve_authenticated_user(db, auth_context)
        latest_insight: dict[str, Any] | None = None
        history_7d: dict[str, Any] | None = None
        prefs_dict: dict[str, Any] | None = None
        if resolved_uid is not None:
            uid_obj = uuid.UUID(resolved_uid)
            latest_insight = await _get_latest_workout_session_insight(db, uid_obj)
            history_7d = await _get_mcp_workout_history_summary(db, uid_obj, 7)
            prefs_resp = await get_workout_preferences(db, uid_obj)
            prefs_dict = prefs_resp.model_dump(by_alias=True, mode="json")
        weekly_insight = _build_weekly_insight(history_7d)
        auto_adj = "neutral"
        if latest_insight is not None:
            if latest_insight["feedback"] == "TOO_HARD" or float(latest_insight["completionRate"]) < 0.5:
                auto_adj = "easier"
            elif latest_insight["feedback"] == "TOO_EASY" or float(latest_insight["completionRate"]) > 0.9:
                auto_adj = "harder"

        current_plan = args["currentPlan"] if isinstance(args.get("currentPlan"), dict) else None
        base_plan = _build_workout_plan(prompt, current_plan, auto_adj)
        preferred_plan = _apply_workout_preferences(base_plan, prefs_dict)
        exercises = await attach_exercise_media(preferred_plan["exercises"], session=db)
        plan = {**preferred_plan, "exercises": exercises}
        return {
            "text": (
                f"Workout ready: {len(exercises)} exercises, about {plan['estimatedTotalMin']} minutes, "
                "with demo links in the workout card."
            ),
            "data": {
                "plan": plan,
                "promptUsed": prompt,
                "userId": resolved_uid,
                "userContextSource": source,
                "autoAdjustment": auto_adj,
                "latestSession": latest_insight,
                "history7d": history_7d,
                "weeklyInsight": weekly_insight,
                "preferences": prefs_dict,
            },
            "meta": {
                "openai/outputTemplate": WORKOUT_WIDGET_TEMPLATE_URI,
                "ui": {"resourceUri": WORKOUT_WIDGET_TEMPLATE_URI},
                "generatedAt": _iso_now(),
            },
        }

    if name == "steadyai.log_workout_session":
        resolved_uid, _ = await _resolve_authenticated_user(db, auth_context)
        session_id = args["sessionId"].strip() if isinstance(args.get("sessionId"), str) else ""
        if not resolved_uid or not session_id:
            raise McpToolError("userId (or authenticated user token) and sessionId are required")
        dur = _as_finite_float(args.get("totalDurationMinutes"))
        comp = _as_finite_float(args.get("completedExercises"))
        tot = _as_finite_float(args.get("totalExercises"))
        if dur is None or comp is None or tot is None:
            raise McpToolError("totalDurationMinutes, completedExercises, and totalExercises must be numbers")
        fb = args.get("feedback")
        req = WorkoutSessionSummaryRequest(
            session_id=session_id,
            started_at=args["startedAt"] if isinstance(args.get("startedAt"), str) else None,
            completed_at=args["completedAt"] if isinstance(args.get("completedAt"), str) else None,
            total_duration_minutes=dur,
            completed_exercises=max(0, math.floor(comp)),
            total_exercises=max(0, math.floor(tot)),
            workout_plan=args["workoutPlan"] if isinstance(args.get("workoutPlan"), dict) else None,
            feedback=str(fb) if fb in _ALLOWED_FEEDBACK else None,
            source_app="steadyai-mcp-workout-widget",
        )
        res = await log_workout_session_summary(
            db,
            user_id=uuid.UUID(resolved_uid),
            payload=req,
            default_source_app="steadyai-mcp-workout-widget",
        )
        data = res.model_dump(by_alias=True, mode="json")
        return {
            "text": f"Workout session saved ({data['recordId']}).",
            "data": data,
        }

    if name == "steadyai.get_current_user_context":
        resolved_uid, source = await _resolve_authenticated_user(db, auth_context)
        return {
            "text": f"Resolved user context ({source})." if resolved_uid else "No user found.",
            "data": {"userId": resolved_uid, "source": source},
        }

    if name == "steadyai.generate_checkin_draft":
        dur = max(0, math.floor(_as_finite_float(args.get("totalDurationMinutes")) or 0.0))
        comp = max(0, math.floor(_as_finite_float(args.get("completedExercises")) or 0.0))
        tot = max(0, math.floor(_as_finite_float(args.get("totalExercises")) or 0.0))
        if tot <= 0:
            raise McpToolError("totalExercises must be greater than 0")
        fb = args.get("feedback")
        fb_clean = str(fb) if fb in _ALLOWED_FEEDBACK else None
        wi_raw = _as_dict(args.get("weeklyInsight"))
        wi = (
            {"headline": wi_raw["headline"], "suggestion": wi_raw["suggestion"]}
            if isinstance(wi_raw.get("headline"), str) and isinstance(wi_raw.get("suggestion"), str)
            else None
        )
        draft = _build_checkin_draft(
            total_duration_minutes=dur,
            completed_exercises=comp,
            total_exercises=tot,
            feedback=fb_clean,
            weekly_insight=wi,
        )
        return {
            "text": draft,
            "data": {"type": "CHECK_IN", "content": draft},
        }

    if name == "steadyai.create_checkin_post":
        content = args["content"].strip() if isinstance(args.get("content"), str) else ""
        if not content:
            raise McpToolError("content is required")
        resolved_uid, _ = await _resolve_authenticated_user(db, auth_context)
        if not resolved_uid:
            raise McpToolError("No user context found. Authenticate to publish check-in post.")
        post = await create_community_post(
            db,
            uuid.UUID(resolved_uid),
            raw_type="CHECK_IN",
            raw_content=content,
        )
        post_data = post.model_dump(by_alias=True, mode="json")
        return {
            "text": "CHECK_IN post created.",
            "data": {
                "postId": post_data["id"],
                "createdAt": post_data["createdAt"],
                "content": post_data["content"],
                "type": post_data["type"],
            },
        }

    if name == "steadyai.update_workout_preferences":
        resolved_uid, _ = await _resolve_authenticated_user(db, auth_context)
        if not resolved_uid:
            raise McpToolError("No user context found. Authenticate to update preferences.")
        impact = args.get("preferredImpact")
        equip = args.get("equipment")
        auto_post = args.get("autoPostCheckIn")
        req_prefs = UpdateWorkoutPreferencesRequest(
            preferred_duration_minutes=_as_finite_float(args.get("preferredDurationMinutes")),
            preferred_impact=str(impact) if impact in _ALLOWED_IMPACT else None,
            equipment=str(equip) if equip in _ALLOWED_EQUIPMENT else None,
            auto_post_check_in=auto_post if type(auto_post) is bool else None,
        )
        updated = await update_workout_preferences(db, user_id=uuid.UUID(resolved_uid), payload=req_prefs)
        return {
            "text": "Workout preferences saved.",
            "data": {"userId": resolved_uid, **updated.model_dump(by_alias=True, mode="json")},
        }

    if name == "steadyai.nutrition_coach":
        meal_text = args["mealText"].strip() if isinstance(args.get("mealText"), str) else ""
        if not meal_text:
            raise McpToolError("mealText is required")
        raw_action = args.get("action")
        action = str(raw_action) if raw_action in _ALLOWED_NUTRITION_ACTIONS else "DEFAULT"
        resolved_uid, _ = await _resolve_authenticated_user(db, auth_context)
        client_obj = http_client if http_client is not None else httpx.AsyncClient(timeout=15.0)
        close_tmp = http_client is None
        try:
            estimation = await estimate_nutrition(meal_text, [], settings=settings, http_client=client_obj)
        finally:
            if close_tmp:
                await client_obj.aclose()

        totals = {
            "calories": sum(float(i.calories) for i in estimation.items),
            "proteinG": sum(float(i.protein_g or 0.0) for i in estimation.items),
            "carbsG": sum(float(i.carbs_g or 0.0) for i in estimation.items),
            "fatG": sum(float(i.fat_g or 0.0) for i in estimation.items),
        }
        today_summary = (
            await _get_nutrition_summary_today(db, uuid.UUID(resolved_uid))
            if resolved_uid is not None
            else None
        )
        tips = _build_nutrition_tips(action, totals)
        primary_map = {
            "LIGHTER": "Lighter version ready.",
            "HIGH_PROTEIN": "Higher-protein version ready.",
            "BALANCED": "Balanced version ready.",
            "SWAP_CARB": "Carb-swap version ready.",
        }
        primary = primary_map.get(action, "Meal analysis ready.")
        items_json = [
            {
                "name": i.name,
                "quantity": i.quantity,
                "unit": i.unit,
                "calories": i.calories,
                "proteinG": i.protein_g,
                "carbsG": i.carbs_g,
                "fatG": i.fat_g,
                "confidence": i.confidence,
            }
            for i in estimation.items
        ]
        return {
            "text": (
                f"{primary} Estimated {_round_js(totals['calories'])} kcal "
                f"with {_round_js(totals['proteinG'])}g protein."
            ),
            "data": {
                "mealText": meal_text,
                "action": action,
                "totals": {
                    "calories": _round_js(totals["calories"]),
                    "proteinG": round(totals["proteinG"], 1),
                    "carbsG": round(totals["carbsG"], 1),
                    "fatG": round(totals["fatG"], 1),
                },
                "items": items_json,
                "itemCount": len(items_json),
                "provider": estimation.provider,
                "tips": tips,
                "todaySummary": today_summary,
                "userId": resolved_uid,
            },
            "meta": {
                "openai/outputTemplate": NUTRITION_WIDGET_TEMPLATE_URI,
                "ui": {"resourceUri": NUTRITION_WIDGET_TEMPLATE_URI},
                "generatedAt": _iso_now(),
            },
        }

    if name == "steadyai.log_nutrition_intake":
        meal_text = args["mealText"].strip() if isinstance(args.get("mealText"), str) else ""
        if not meal_text:
            raise McpToolError("mealText is required")
        resolved_uid, _ = await _resolve_authenticated_user(db, auth_context)
        if not resolved_uid:
            raise McpToolError("No user context found. Authenticate to log nutrition.")
        ingest_req = IngestNutritionRequest(
            input_type="TEXT",
            raw_text=meal_text,
            consumed_at=args["consumedAt"] if isinstance(args.get("consumedAt"), str) else None,
        )
        entry = await ingest_nutrition_entry(
            db,
            user_id=uuid.UUID(resolved_uid),
            payload=ingest_req,
            settings=settings,
            http_client=http_client,
        )
        entry_data = entry.model_dump(by_alias=True, mode="json")
        today_summary = await _get_nutrition_summary_today(db, uuid.UUID(resolved_uid))
        suffix = "y" if today_summary["entries"] == 1 else "ies"
        return {
            "text": (
                f"Meal logged. Today: {_round_js(today_summary['calories'])} kcal "
                f"across {today_summary['entries']} entr{suffix}."
            ),
            "data": {
                "mealText": meal_text,
                "entryId": entry_data["id"],
                "consumedAt": entry_data["consumedAt"],
                "totals": {
                    "calories": _round_js(float(entry_data.get("totalCalories") or 0)),
                    "proteinG": float(entry_data.get("totalProteinG") or 0),
                    "carbsG": float(entry_data.get("totalCarbsG") or 0),
                    "fatG": float(entry_data.get("totalFatG") or 0),
                },
                "todaySummary": today_summary,
                "userId": resolved_uid,
            },
            "meta": {
                "openai/outputTemplate": NUTRITION_WIDGET_TEMPLATE_URI,
                "ui": {"resourceUri": NUTRITION_WIDGET_TEMPLATE_URI},
                "generatedAt": _iso_now(),
            },
        }

    raise McpToolError(f"Unknown tool: {name}")
