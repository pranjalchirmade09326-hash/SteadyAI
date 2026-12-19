from __future__ import annotations

import math
import re
from typing import Any

from app.agents.prompts import (
    HABIT_COACH_SCHEMA_VERSION,
    HABIT_COACH_SYSTEM_PROMPT,
    build_habit_coach_prompt,
)
from app.services.llm import LlmClient, LlmError, extract_json_object

SHAMING_TERMS = ("lazy", "failure", "bad", "weak", "pathetic", "undisciplined", "worthless")
_SHAMING_PATTERNS = tuple(re.compile(rf"\b{term}\b", re.IGNORECASE) for term in SHAMING_TERMS)


def _compact_text(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    normalized = re.sub(r"\s+", " ", value).strip()
    return normalized or fallback


def sanitize_habit_tone(text: str) -> str:
    """Replace shaming terms with 'off-track' verbatim from habitCoach.agent.ts."""
    cleaned = text
    for pattern in _SHAMING_PATTERNS:
        cleaned = pattern.sub("off-track", cleaned)
    return cleaned


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_float(value: Any, fallback: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return fallback
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else fallback
    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError:
            return fallback
        return parsed if math.isfinite(parsed) else fallback
    return fallback


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _clamp_days(value: Any) -> int:
    parsed = _safe_float(value, float("nan"))
    if not math.isfinite(parsed):
        return 7
    return min(max(_js_round(parsed), 1), 14)


def _clamp_count(value: Any) -> int:
    return max(0, math.floor(_safe_float(value, 0.0)))


def _normalize_summary(raw: dict[str, Any]) -> dict[str, Any]:
    total_check_ins = _clamp_count(raw.get("totalCheckIns"))
    completed = _clamp_count(raw.get("completedCheckIns"))
    partial = _clamp_count(raw.get("partialCheckIns"))
    skipped = _clamp_count(raw.get("skippedCheckIns"))
    computed_rate = completed / total_check_ins if total_check_ins > 0 else 0.0
    completion_rate = min(max(_safe_float(raw.get("completionRate"), computed_rate), 0.0), 1.0)

    def _opt_text(key: str) -> str | None:
        val = raw.get(key)
        if not isinstance(val, str):
            return None
        cleaned = _compact_text(val, "")
        return cleaned or None

    return {
        "challengeId": _opt_text("challengeId"),
        "participationStatus": _opt_text("participationStatus"),
        "periodDays": min(max(math.floor(_safe_float(raw.get("periodDays"), 7.0)), 1), 30),
        "totalCheckIns": total_check_ins,
        "completedCheckIns": completed,
        "partialCheckIns": partial,
        "skippedCheckIns": skipped,
        "completionRate": completion_rate,
        "lastCheckInAt": _opt_text("lastCheckInAt"),
    }


def build_habit_coach_fallback(summary: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic habit coach fallback verbatim from Node habitCoach.agent.ts."""
    completion_rate_pct = _js_round(float(summary.get("completionRate", 0.0)) * 100)
    if completion_rate_pct >= 70:
        reflection = (
            f"You kept steady momentum this week with a {completion_rate_pct}% completion rate. "
            "Your consistency shows a stable routine you can keep building on."
        )
    else:
        reflection = (
            "You logged progress this week, and each check-in adds useful momentum. "
            f"A {completion_rate_pct}% completion rate suggests the routine can be simplified for better consistency."
        )

    return {
        "schemaVersion": "v1",
        "weeklyReflection": sanitize_habit_tone(reflection),
        "habitAdjustment": {
            "title": "Use a smaller daily baseline",
            "action": (
                "Set one minimum daily action that can be finished in under 10 minutes "
                "and complete it before your main task."
            ),
            "whyItHelps": "A smaller starting step lowers friction and makes consistency easier on busy days.",
            "difficulty": "easy",
            "nextCheckInDays": 7,
        },
        "toneCheck": {
            "supportive": True,
            "nonJudgmental": True,
            "noShamingLanguage": True,
        },
    }


def normalize_habit_coach_result(raw: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    """Normalize LLM habit reflection output and sanitize shaming terms."""
    adjustment = _as_dict(raw.get("habitAdjustment"))
    fb_adj = fallback["habitAdjustment"]
    difficulty = "moderate" if adjustment.get("difficulty") == "moderate" else "easy"

    return {
        "schemaVersion": HABIT_COACH_SCHEMA_VERSION,
        "weeklyReflection": sanitize_habit_tone(_compact_text(raw.get("weeklyReflection"), fallback["weeklyReflection"])),
        "habitAdjustment": {
            "title": _compact_text(adjustment.get("title"), fb_adj["title"]),
            "action": _compact_text(adjustment.get("action"), fb_adj["action"]),
            "whyItHelps": _compact_text(adjustment.get("whyItHelps"), fb_adj["whyItHelps"]),
            "difficulty": difficulty,
            "nextCheckInDays": _clamp_days(adjustment.get("nextCheckInDays")),
        },
        "toneCheck": {
            "supportive": True,
            "nonJudgmental": True,
            "noShamingLanguage": True,
        },
    }


async def generate_weekly_habit_reflection(
    summary_input: str | dict[str, Any],
    *,
    llm_client: LlmClient,
) -> dict[str, Any]:
    """Generate a normalized weekly habit reflection with deterministic fallback on errors."""
    parsed_input = extract_json_object(summary_input) if isinstance(summary_input, str) else _as_dict(summary_input)
    summary = _normalize_summary(parsed_input)
    fallback = build_habit_coach_fallback(summary)
    prompt = build_habit_coach_prompt(summary)

    try:
        response = await llm_client.generate_text(
            prompt=prompt,
            system_prompt=HABIT_COACH_SYSTEM_PROMPT,
            temperature=0.1,
            max_output_tokens=700,
        )
        parsed = extract_json_object(response)
        return normalize_habit_coach_result(parsed, fallback)
    except LlmError:
        return fallback
