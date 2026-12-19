from __future__ import annotations

import math
import re
from typing import Any

from app.agents.prompts import (
    MEAL_PLAN_SCHEMA_VERSION,
    MEAL_PLANNING_SYSTEM_PROMPT,
    build_meal_planning_prompt,
)
from app.core.timeutil import utc_now
from app.services.llm import LlmClient, LlmError, extract_json_object

VALID_SLOTS = ("breakfast", "lunch", "dinner", "snack")
VALID_GROCERY_CATEGORIES = ("produce", "protein", "grains", "dairy", "pantry", "other")
UNSUPPORTIVE_TERMS = ("strict", "perfect", "failure", "bad", "lazy", "guilt", "punish")
_UNSUPPORTIVE_PATTERNS = tuple(re.compile(rf"\b{term}\b", re.IGNORECASE) for term in UNSUPPORTIVE_TERMS)


def _compact_text(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    normalized = re.sub(r"\s+", " ", value).strip()
    return normalized or fallback


def sanitize_meal_tone(value: Any, fallback: str) -> str:
    """Replace unsupportive wording with 'steady' verbatim from mealPlanning.agent.ts."""
    cleaned = _compact_text(value, fallback)
    for pattern in _UNSUPPORTIVE_PATTERNS:
        cleaned = pattern.sub("steady", cleaned)
    return cleaned


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_num(value: Any) -> float | int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else 0
    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError:
            return 0
        return parsed if math.isfinite(parsed) else 0
    return 0


def _to_string_array(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _normalize_meals(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in value:
        source = _as_dict(item)
        slot_raw = _compact_text(source.get("slot"), "")
        if slot_raw not in VALID_SLOTS:
            continue
        normalized.append(
            {
                "slot": slot_raw,
                "name": _compact_text(source.get("name"), "Simple meal option"),
                "portion": _compact_text(source.get("portion"), "1 serving"),
                "reason": sanitize_meal_tone(
                    source.get("reason"),
                    "Supportive fit for your goals, preferences, and schedule",
                ),
            }
        )
    return normalized


def _normalize_days(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    by_day: dict[int, dict[str, Any]] = {}
    for item in value:
        source = _as_dict(item)
        raw_day = source.get("day")
        if isinstance(raw_day, bool):
            continue
        try:
            day_num = float(raw_day) if raw_day is not None else float("nan")
        except (TypeError, ValueError):
            continue
        if day_num not in (1.0, 2.0, 3.0):
            continue
        day_int = int(day_num)
        if day_int not in by_day:
            by_day[day_int] = {"day": day_int, "meals": _normalize_meals(source.get("meals"))}
    return [by_day[k] for k in sorted(by_day)]


def _normalize_grocery_list(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, str]] = []
    for item in value:
        source = _as_dict(item)
        category_raw = _compact_text(source.get("category"), "other")
        category = category_raw if category_raw in VALID_GROCERY_CATEGORIES else "other"
        items.append(
            {
                "item": _compact_text(source.get("item"), "item"),
                "quantity": _compact_text(source.get("quantity"), "1"),
                "category": category,
            }
        )
    return items


def build_meal_plan_fallback(summary: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic 3-day meal plan fallback verbatim from Node mealPlanning.agent.ts."""
    profile = _as_dict(summary.get("profile"))
    diet_prefs = profile.get("dietaryPreferences")
    preference_hint = diet_prefs[0] if isinstance(diet_prefs, list) and diet_prefs and isinstance(diet_prefs[0], str) else "balanced"

    days = [
        {
            "day": day,
            "meals": [
                {
                    "slot": "breakfast",
                    "name": f"{preference_hint} oatmeal bowl",
                    "portion": "1 bowl",
                    "reason": "Simple start that supports steady energy and a manageable morning routine.",
                },
                {
                    "slot": "lunch",
                    "name": "grain bowl with mixed vegetables and protein",
                    "portion": "1 plate",
                    "reason": "Easy to prep and repeat, helping you stay consistent on busy days.",
                },
                {
                    "slot": "dinner",
                    "name": "stir-fry with vegetables and protein",
                    "portion": "1 plate",
                    "reason": "Flexible ingredients make this easier to adapt to your schedule and preferences.",
                },
                {
                    "slot": "snack",
                    "name": "fruit and nuts",
                    "portion": "1 small serving",
                    "reason": "Convenient option that supports steady momentum between meals.",
                },
            ],
        }
        for day in (1, 2, 3)
    ]

    return {
        "schemaVersion": "v1",
        "days": days,
        "groceryList": [
            {"item": "rolled oats", "quantity": "1 bag", "category": "grains"},
            {"item": "mixed vegetables", "quantity": "6 cups", "category": "produce"},
            {"item": "protein source (beans/tofu/chicken)", "quantity": "6 servings", "category": "protein"},
            {"item": "fruit", "quantity": "9 pieces", "category": "produce"},
            {"item": "nuts or seeds", "quantity": "1 pack", "category": "pantry"},
            {"item": "olive oil", "quantity": "1 bottle", "category": "pantry"},
        ],
        "reasoning": {
            "approach": "Focus on simple repeatable meals that fit your goal, preferences, and schedule in a realistic way.",
            "constraintsApplied": ["3-day plan", "compact grocery list", "non-medical language only"],
            "safetyNote": (
                "For planning support only; not medical guidance. You can adjust portions and ingredients "
                "based on your comfort and needs."
            ),
        },
    }


def normalize_meal_plan_result(raw: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    """Normalize LLM meal plan output; require exactly 3 days [1, 2, 3] else return fallback."""
    days = _normalize_days(raw.get("days"))
    if len(days) != 3:
        return fallback

    grocery_list = _normalize_grocery_list(raw.get("groceryList"))
    reasoning = _as_dict(raw.get("reasoning"))
    raw_constraints = reasoning.get("constraintsApplied")
    constraints = (
        [c for c in (_compact_text(x, "") for x in raw_constraints) if c][:12]
        if isinstance(raw_constraints, list)
        else fallback["reasoning"]["constraintsApplied"]
    )

    return {
        "schemaVersion": MEAL_PLAN_SCHEMA_VERSION,
        "days": days,
        "groceryList": grocery_list if grocery_list else fallback["groceryList"],
        "reasoning": {
            "approach": sanitize_meal_tone(reasoning.get("approach"), fallback["reasoning"]["approach"]),
            "constraintsApplied": constraints,
            "safetyNote": sanitize_meal_tone(reasoning.get("safetyNote"), fallback["reasoning"]["safetyNote"]),
        },
    }


def _as_mcp_summary(raw: dict[str, Any]) -> dict[str, Any]:
    profile = _as_dict(raw.get("profile"))
    challenge = _as_dict(raw.get("challengeActivity"))
    community = _as_dict(raw.get("communityEngagement"))
    purchases = _as_dict(raw.get("purchaseHistory"))
    check_ins = _as_dict(challenge.get("checkIns"))
    now_iso = utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _opt_text(obj: dict[str, Any], key: str) -> str | None:
        val = obj.get(key)
        if not isinstance(val, str):
            return None
        cleaned = _compact_text(val, "")
        return cleaned or None

    return {
        "schemaVersion": "v1",
        "generatedAt": _compact_text(raw.get("generatedAt"), now_iso),
        "userId": _compact_text(raw.get("userId"), "unknown-user"),
        "profile": {
            "onboardingCompleted": bool(profile.get("onboardingCompleted")),
            "primaryGoal": _opt_text(profile, "primaryGoal"),
            "experienceLevel": _opt_text(profile, "experienceLevel"),
            "dietaryPreferences": _to_string_array(profile.get("dietaryPreferences")),
            "timeAvailability": _opt_text(profile, "timeAvailability"),
        },
        "challengeActivity": {
            "activeChallengeId": _opt_text(challenge, "activeChallengeId"),
            "participationStatus": _opt_text(challenge, "participationStatus"),
            "checkIns": {
                "total": _safe_num(check_ins.get("total")),
                "completed": _safe_num(check_ins.get("completed")),
                "partial": _safe_num(check_ins.get("partial")),
                "skipped": _safe_num(check_ins.get("skipped")),
                "completionRate": _safe_num(check_ins.get("completionRate")),
                "lastCheckInAt": _opt_text(check_ins, "lastCheckInAt"),
            },
        },
        "communityEngagement": {
            "postsCount": _safe_num(community.get("postsCount")),
            "reactionsGivenCount": _safe_num(community.get("reactionsGivenCount")),
            "reactionsReceivedCount": _safe_num(community.get("reactionsReceivedCount")),
            "lastPostAt": _opt_text(community, "lastPostAt"),
        },
        "purchaseHistory": {
            "totalPurchases": _safe_num(purchases.get("totalPurchases")),
            "totalSpentCents": _safe_num(purchases.get("totalSpentCents")),
            "averageOrderValueCents": _safe_num(purchases.get("averageOrderValueCents")),
            "lastPurchaseAt": _opt_text(purchases, "lastPurchaseAt"),
            "topProductIds": _to_string_array(purchases.get("topProductIds")),
        },
        "safety": {"piiIncluded": False, "rawHealthDataIncluded": False},
    }


async def generate_three_day_meal_plan(
    user_summary_input: str | dict[str, Any],
    *,
    llm_client: LlmClient,
) -> dict[str, Any]:
    """Generate a normalized 3-day meal plan, falling back deterministically on any LLM/JSON error."""
    if isinstance(user_summary_input, str):
        parsed_input = extract_json_object(user_summary_input)
    else:
        parsed_input = _as_dict(user_summary_input)

    summary = _as_mcp_summary(parsed_input)
    fallback = build_meal_plan_fallback(summary)
    prompt = build_meal_planning_prompt(summary)

    try:
        response = await llm_client.generate_text(
            prompt=prompt,
            system_prompt=MEAL_PLANNING_SYSTEM_PROMPT,
            max_output_tokens=1600,
            temperature=0.1,
        )
        parsed = extract_json_object(response)
        return normalize_meal_plan_result(parsed, fallback)
    except LlmError:
        return fallback
