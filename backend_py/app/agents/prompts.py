from __future__ import annotations

import json
import math
from typing import Any

MEAL_PLAN_SCHEMA_VERSION = "v1"
HABIT_COACH_SCHEMA_VERSION = "v1"
COMMUNITY_GUIDE_SCHEMA_VERSION = "v1"

MEAL_PLANNING_SYSTEM_PROMPT = (
    "Return strict JSON only. Do not include medical claims. Keep rationale practical and lifestyle-oriented."
)
HABIT_COACH_SYSTEM_PROMPT = (
    "Return strict JSON only. Use supportive, non-judgmental coaching language. Do not provide medical advice."
)
COMMUNITY_GUIDE_SYSTEM_PROMPT = (
    "Return strict JSON only. Do not rank users. Do not use popularity signals. Keep suggestions encouraging and neutral."
)
EDUCATOR_LESSON_SYSTEM_PROMPT = (
    "You are an expert educator, coach, and trainer. Return only a short lesson. Do not use shaming language. "
    "Do not offer medical advice. Do not refer to yourself as an AI. Keep response to less than 220 words."
)
EDUCATOR_MYTH_SYSTEM_PROMPT = (
    "Use supportive language only. Avoid confrontational terms. Output strict JSON only."
)


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _compact_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def build_meal_planning_prompt(user_summary: dict[str, Any]) -> str:
    """Build meal planning prompt verbatim from src/agents/mealPlanning.prompt.ts."""
    summary_json = _compact_json(user_summary)
    profile = user_summary.get("profile")
    profile_dict = profile if isinstance(profile, dict) else {}
    raw_goal = profile_dict.get("primaryGoal")
    goal = raw_goal if isinstance(raw_goal, str) and raw_goal else "balanced wellness"
    dietary_raw = profile_dict.get("dietaryPreferences")
    if isinstance(dietary_raw, list) and len(dietary_raw) > 0:
        dietary = f"Dietary constraints: {', '.join(str(x) for x in dietary_raw)}."
    else:
        dietary = "No specific dietary restrictions."

    return "\n".join(
        [
            "You are an expert meal planning assistant for a wellness app.",
            f"User goal: {goal}.",
            dietary,
            "Create a practical, varied 3-day meal plan with a full grocery list.",
            "Base all suggestions on the user context provided. Make lifestyle-friendly, non-medical suggestions.",
            "Use warm, encouraging language throughout.",
            "",
            "Hard requirements:",
            "- Return strict JSON only — no markdown, no code fences, no comments, no extra keys.",
            "- Exactly 3 day objects with day values 1, 2, 3.",
            "- Each day must have exactly 4 meal slots: breakfast, lunch, dinner, snack.",
            "- Each meal must include: name, portion, calories (number), proteinG (number), carbsG (number), fiberG (number), and a brief reason.",
            "- Calories should be realistic (breakfast 300-500, lunch 400-600, dinner 450-650, snack 100-250).",
            "- Include reasoning as plain lifestyle rationale only — no medical advice.",
            "- Keep output compact and deterministic in structure.",
            "",
            "Output JSON schema:",
            "{",
            '  "schemaVersion": "v1",',
            '  "planTitle": "string",',
            '  "days": [',
            "    {",
            '      "day": 1,',
            '      "totalCalories": number,',
            '      "meals": [',
            "        {",
            '          "slot": "breakfast|lunch|dinner|snack",',
            '          "name": "string",',
            '          "portion": "string",',
            '          "calories": number,',
            '          "proteinG": number,',
            '          "carbsG": number,',
            '          "fiberG": number,',
            '          "reason": "1 sentence lifestyle rationale"',
            "        }",
            "      ]",
            "    }",
            "  ],",
            '  "groceryList": [',
            '    { "item": "string", "quantity": "string", "category": "produce|protein|grains|dairy|pantry|other" }',
            "  ],",
            '  "reasoning": {',
            '    "approach": "string",',
            '    "constraintsApplied": ["string"],',
            '    "safetyNote": "string"',
            "  }",
            "}",
            f"User context: {summary_json}",
        ]
    )


def build_habit_coach_prompt(summary: dict[str, Any]) -> str:
    """Build habit coach prompt verbatim from src/agents/habitCoach.prompt.ts."""
    user_note = summary.get("userNote")
    user_context = f'The user said: "{user_note}". Address this directly in your reflection.' if user_note else ""
    period_days = summary.get("periodDays")
    period_num = int(period_days) if isinstance(period_days, (int, float)) and not isinstance(period_days, bool) else 0
    completed = summary.get("completedCheckIns", 0)
    total = summary.get("totalCheckIns", 0)
    rate_raw = summary.get("completionRate", 0)
    rate = float(rate_raw) if isinstance(rate_raw, (int, float)) and not isinstance(rate_raw, bool) else 0.0
    check_in_rate = (
        f"{completed} of {total} check-ins completed ({_js_round(rate * 100)}% completion rate over {period_num} days)."
        if period_num > 0
        else "No check-in data available yet."
    )

    return "\n".join(
        [
            "You are a supportive, knowledgeable habit coach for a wellness app.",
            "Your role is to help users build sustainable habits through compassionate guidance.",
            user_context,
            "Write a personalized weekly reflection based on the user's check-in data.",
            "Then suggest exactly one specific, actionable habit adjustment.",
            "Rules:",
            "- Use warm, encouraging language — never shame or criticize.",
            "- Make the weekly reflection 2-3 sentences that acknowledge both wins AND challenges.",
            "- The habit adjustment must be concrete and immediately actionable today.",
            "- Do not provide medical advice, diagnosis, or treatment recommendations.",
            "- Return strict JSON only — no markdown, no extra keys, no code fences.",
            f"User stats: {check_in_rate}",
            "Required JSON output schema:",
            "{",
            '  "schemaVersion": "v1",',
            '  "weeklyReflection": "2-3 sentences acknowledging progress and challenges with warmth",',
            '  "habitAdjustment": {',
            '    "title": "Short action title (max 8 words)",',
            '    "action": "Specific step the user can take today or this week",',
            '    "whyItHelps": "Brief explanation of the benefit (1-2 sentences)",',
            '    "difficulty": "easy|moderate",',
            '    "estimatedMinutesPerDay": number,',
            '    "nextCheckInDays": number',
            "  },",
            '  "encouragementScore": number_0_to_10,',
            '  "contextualTip": "One practical tip relevant to the user\'s current streak or pattern",',
            '  "toneCheck": {',
            '    "supportive": true,',
            '    "nonJudgmental": true,',
            '    "noShamingLanguage": true',
            "  }",
            "}",
            f"Full input summary: {_compact_json(summary)}",
        ]
    )


def build_community_guide_prompt(input_data: dict[str, Any]) -> str:
    """Build community guide prompt verbatim from src/agents/communityGuide.prompt.ts."""
    posts_count = input_data.get("postsCount", 0)
    posts_num = int(posts_count) if isinstance(posts_count, (int, float)) and not isinstance(posts_count, bool) else 0
    if posts_num == 0:
        activity_level = "new or inactive member"
    elif posts_num < 5:
        activity_level = "occasional contributor"
    else:
        activity_level = "active community member"

    reactions_given = input_data.get("reactionsGivenCount", 0)
    user_query = input_data.get("userQuery")
    query_context = f'The user asked: "{user_query}". Tailor your suggestions to this request.' if user_query else ""

    ch_ctx = input_data.get("challengeContext")
    if isinstance(ch_ctx, dict) and ch_ctx.get("challengeId"):
        comp_raw = ch_ctx.get("completionRate")
        comp = float(comp_raw) if isinstance(comp_raw, (int, float)) and not isinstance(comp_raw, bool) else 0.0
        challenge_info = f"User is in an active challenge with {_js_round(comp * 100)}% completion rate."
    else:
        challenge_info = "User is not currently in an active challenge."

    return "\n".join(
        [
            "You are a community engagement coach for a wellness app.",
            f"The user is a {activity_level} ({posts_num} posts, {reactions_given} reactions given).",
            challenge_info,
            query_context,
            "Generate 2-3 practical, specific, encouraging suggestions to help this user engage authentically.",
            "",
            "Rules:",
            "- Return strict JSON only — no markdown, no code fences.",
            "- Do not rank members by popularity or follower count.",
            '- Do not reference likes, follower counts, or "top users".',
            '- Suggested post content must be specific, not generic ("Share your experience" is too vague).',
            "- Peer outreach prompts should feel personal and warm, not transactional.",
            "- Use neutral, encouraging language throughout.",
            "",
            "Output schema:",
            "{",
            '  "schemaVersion": "v1",',
            '  "engagementApproach": "1-2 sentence strategy tailored to this user\'s activity level and goals",',
            '  "suggestedPosts": [',
            "    {",
            '      "title": "Specific post title (not generic)",',
            '      "contentPrompt": "Detailed prompt the user can use verbatim or adapt",',
            '      "postType": "WIN|QUESTION|CHECK_IN",',
            '      "reason": "Why this post would resonate with the community"',
            "    }",
            "  ],",
            '  "suggestedPeers": [',
            "    {",
            '      "peerUserId": "string",',
            '      "outreachPrompt": "Specific message template the user can send",',
            '      "reason": "What they have in common or why connecting makes sense"',
            "    }",
            "  ],",
            '  "quickWin": "One simple action the user can take in the next 5 minutes to engage"',
            "}",
            f"Full input context: {_compact_json(input_data)}",
        ]
    )


def build_lesson_prompt(*, user_question: str, thread_context: str | None = None) -> str:
    """Build educator lesson prompt verbatim from src/services/educator.prompt.ts."""
    lines = [f"Question: {user_question}"]
    if thread_context:
        lines.append(f"Thread context: {thread_context}")
    lines.append("Return a concise educational answer with practical, non-medical guidance.")
    return "\n".join(lines)


def build_myth_correction_prompt(*, community_post_text: str, thread_context: str | None = None) -> str:
    """Build educator myth-correction prompt verbatim from src/services/educator.prompt.ts."""
    lines = [f"Community post: {community_post_text}"]
    if thread_context:
        lines.append(f"Thread context: {thread_context}")
    lines.append("Return JSON with suggestedCorrection, context, and citations.")
    return "\n".join(lines)
