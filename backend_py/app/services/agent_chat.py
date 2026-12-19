from __future__ import annotations

import re
from typing import Any, Literal

from app.agents.community_guide import generate_community_guide
from app.agents.habit_coach import generate_weekly_habit_reflection
from app.agents.meal_planning import generate_three_day_meal_plan
from app.core.errors import AppError
from app.services.llm import LlmClient
from app.services.mcp_user_summary import generate_mcp_user_summary

AgentChatType = Literal["MEAL_PLANNER", "HABIT_COACH", "COMMUNITY_GUIDE"]
ALLOWED_AGENT_TYPES = frozenset({"MEAL_PLANNER", "HABIT_COACH", "COMMUNITY_GUIDE"})


def compact_prompt(prompt: str) -> str:
    """Normalize whitespace and slice to 500 Unicode code points (DIVERGENCES #36 vs JS UTF-16)."""
    return re.sub(r"\s+", " ", prompt).strip()[:500]


def extract_focus_topics(prompt: str) -> list[str]:
    """Extract up to 5 lowercase alphanumeric tokens of length >= 4."""
    parts = re.split(r"[^a-z0-9]+", prompt.lower())
    return [part.strip() for part in parts if len(part.strip()) >= 4][:5]


def _summarize_meal_plan(result: dict[str, Any]) -> str:
    plan_title = result.get("planTitle")
    title_line = f"Here's your plan: {plan_title}." if plan_title else "Here's your 3-day meal plan."

    day_previews: list[str] = []
    for day in result.get("days", []):
        meals = day.get("meals", [])[:3]
        menu = ", ".join(str(m.get("name", "")) for m in meals)
        raw_total = day.get("totalCalories")
        if isinstance(raw_total, (int, float)) and not isinstance(raw_total, bool):
            total_cals = raw_total
        else:
            total_cals = sum(
                m.get("calories", 0)
                for m in meals
                if isinstance(m.get("calories"), (int, float)) and not isinstance(m.get("calories"), bool)
            )
        cal_suffix = f" (~{total_cals} cal)" if total_cals > 0 else ""
        day_previews.append(f"Day {day.get('day')}: {menu}{cal_suffix}")

    grocery_preview = ", ".join(str(item.get("item", "")) for item in result.get("groceryList", [])[:6])
    reasoning = result.get("reasoning", {})
    approach = str(reasoning.get("approach", ""))
    safety_note = str(reasoning.get("safetyNote", ""))
    return f"{title_line} {approach}\n\n{' | '.join(day_previews)}.\n\nShopping list highlights: {grocery_preview}.\n\n{safety_note}"


def _summarize_habit_reflection(result: dict[str, Any]) -> str:
    reflection = str(result.get("weeklyReflection", ""))
    adjustment = result.get("habitAdjustment", {})
    tip = str(result.get("contextualTip") or "")
    difficulty_label = "Easy win" if adjustment.get("difficulty") == "easy" else "Moderate challenge"
    est_mins = adjustment.get("estimatedMinutesPerDay")
    minutes_hint = f" (~{est_mins} min/day)" if est_mins else ""
    tip_line = f"\n💡 Tip: {tip}" if tip else ""
    return (
        f"{reflection}\n\n"
        f"**Next step — {adjustment.get('title', '')}**: {adjustment.get('action', '')}\n"
        f"*Why it helps*: {adjustment.get('whyItHelps', '')} {difficulty_label}{minutes_hint}.\n"
        f"{tip_line}"
    ).strip()


def _summarize_community_guide(result: dict[str, Any]) -> str:
    approach = str(result.get("engagementApproach", ""))
    posts = result.get("suggestedPosts", [])
    peers = result.get("suggestedPeers", [])
    quick_win = result.get("quickWin")

    if posts:
        post = posts[0]
        post_line = f"**Post idea — {post.get('title', '')}**: {post.get('contentPrompt', '')} ({post.get('reason', '')})"
    else:
        post_line = "**Post idea**: Share one small win and one honest challenge from this week."

    if peers:
        peer = peers[0]
        peer_line = f"**Peer connection**: {peer.get('outreachPrompt', '')}"
    else:
        peer_line = "**Peer outreach**: Send one supportive check-in to a community member today."

    quick_win_line = f"\n\n⚡ Quick win: {quick_win}" if quick_win else ""
    return f"{approach}\n\n{post_line}\n\n{peer_line}{quick_win_line}"


async def generate_agent_chat_reply(
    *,
    agent_type: str,
    prompt: str,
    llm_client: LlmClient,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Dispatch agent chat prompt to MEAL_PLANNER, HABIT_COACH, or COMMUNITY_GUIDE."""
    if agent_type not in ALLOWED_AGENT_TYPES:
        raise AppError(400, "agentType must be one of MEAL_PLANNER, HABIT_COACH, COMMUNITY_GUIDE")

    normalized_prompt = compact_prompt(prompt)
    if not normalized_prompt:
        raise AppError(400, "prompt is required")

    user_summary = (
        context
        if context is not None
        else generate_mcp_user_summary(
            {
                "profile": {
                    "userId": "anonymous",
                    "onboardingCompleted": False,
                    "primaryGoal": None,
                    "experienceLevel": None,
                    "dietaryPreferences": [],
                    "timeAvailability": None,
                }
            }
        )
    )

    if agent_type == "MEAL_PLANNER":
        base_profile = user_summary.get("profile", {})
        joined_goal = "; ".join(
            part for part in (base_profile.get("primaryGoal"), normalized_prompt) if isinstance(part, str) and part
        )
        meal_summary = {
            **user_summary,
            "profile": {
                **base_profile,
                "primaryGoal": joined_goal,
            },
        }
        result = await generate_three_day_meal_plan(meal_summary, llm_client=llm_client)
        total_meals = sum(len(d.get("meals", [])) for d in result.get("days", []))
        reasoning = result.get("reasoning", {})
        return {
            "text": _summarize_meal_plan(result),
            "reasoning": [
                {"title": "Prompt parsed", "detail": f'Captured planning focus: "{normalized_prompt}".'},
                {"title": "Approach", "detail": str(reasoning.get("approach", ""))},
                {"title": "Days planned", "detail": f"{len(result.get('days', []))} days with {total_meals} meals total."},
                {"title": "Safety", "detail": str(reasoning.get("safetyNote", ""))},
            ],
        }

    if agent_type == "HABIT_COACH":
        challenge_activity = user_summary.get("challengeActivity", {})
        check_ins = challenge_activity.get("checkIns", {})
        summary = {
            "challengeId": challenge_activity.get("activeChallengeId"),
            "participationStatus": challenge_activity.get("participationStatus") or "NOT_ENROLLED",
            "periodDays": 7,
            "totalCheckIns": check_ins.get("total", 0),
            "completedCheckIns": check_ins.get("completed", 0),
            "partialCheckIns": check_ins.get("partial", 0),
            "skippedCheckIns": check_ins.get("skipped", 0),
            "completionRate": check_ins.get("completionRate", 0),
            "lastCheckInAt": check_ins.get("lastCheckInAt"),
            "userNote": normalized_prompt,
        }
        result = await generate_weekly_habit_reflection(summary, llm_client=llm_client)
        enc = result.get("encouragementScore")
        enc_text = str(enc) if enc is not None else "N/A"
        return {
            "text": _summarize_habit_reflection(result),
            "reasoning": [
                {"title": "Tone", "detail": "Supportive and non-judgmental language applied."},
                {"title": "Focus", "detail": f'Weekly adjustment centered around: "{normalized_prompt}".'},
                {"title": "Actionability", "detail": f"Suggested difficulty: {result['habitAdjustment']['difficulty']}."},
                {"title": "Encouragement", "detail": f"Encouragement score: {enc_text}/10"},
            ],
        }

    community_eng = user_summary.get("communityEngagement", {})
    engagement_summary = {
        "userId": user_summary.get("userId", "anonymous"),
        "postsCount": community_eng.get("postsCount", 0),
        "reactionsGivenCount": community_eng.get("reactionsGivenCount", 0),
        "reactionsReceivedCount": community_eng.get("reactionsReceivedCount", 0),
        "lastPostAt": community_eng.get("lastPostAt"),
        "focusTopics": extract_focus_topics(normalized_prompt),
        "availablePeers": [],
        "userQuery": normalized_prompt,
    }
    result = await generate_community_guide(engagement_summary, llm_client=llm_client)
    return {
        "text": _summarize_community_guide(result),
        "reasoning": [
            {"title": "Intent", "detail": f'Used your context to shape community suggestions: "{normalized_prompt}".'},
            {"title": "Fairness", "detail": "No popularity ranking was used in recommendations."},
            {"title": "Quick win", "detail": "One fast action identified for immediate engagement."},
            {"title": "Execution", "detail": "Selected one post prompt and one outreach prompt for low-friction action."},
        ],
    }
