from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.agents.community_guide import generate_community_guide
from app.agents.habit_coach import generate_weekly_habit_reflection
from app.agents.meal_planning import generate_three_day_meal_plan
from app.agents.prompts import (
    COMMUNITY_GUIDE_SYSTEM_PROMPT,
    EDUCATOR_LESSON_SYSTEM_PROMPT,
    EDUCATOR_MYTH_SYSTEM_PROMPT,
    HABIT_COACH_SYSTEM_PROMPT,
    MEAL_PLANNING_SYSTEM_PROMPT,
    build_community_guide_prompt,
    build_habit_coach_prompt,
    build_lesson_prompt,
    build_meal_planning_prompt,
    build_myth_correction_prompt,
)
from app.agents.runtime import (
    CAPABILITIES,
    AgentToolLoopError,
    ToolSpec,
    dispatch_tool_call,
    run_tool_loop,
    steady_ai_internal_runtime,
)
from app.core.errors import AppError
from app.services.agent_chat import compact_prompt, extract_focus_topics
from app.services.educator import (
    DISCLAIMER,
    MAX_WORDS,
    enforce_constraints,
    generate_educator_lesson,
    generate_myth_correction,
    truncate_to_words,
)
from app.services.llm import FakeLlmAdapter, LlmClient, LlmError
from app.services.mcp_user_summary import generate_mcp_user_summary

SNAPSHOT_PATH = Path(__file__).with_name("prompt_snapshots.json")


def _fake_client(*responses: str | Exception) -> LlmClient:
    adapter = FakeLlmAdapter(responses=list(responses))
    return LlmClient(default_provider="fake", default_timeout_ms=1000, adapters=[adapter])


def _sample_prompts() -> dict[str, str]:
    meal_summary: dict[str, Any] = {
        "schemaVersion": "v1",
        "userId": "u-1",
        "profile": {"primaryGoal": "Consistency", "dietaryPreferences": ["vegan"]},
    }
    habit_summary: dict[str, Any] = {
        "periodDays": 7,
        "totalCheckIns": 5,
        "completedCheckIns": 4,
        "completionRate": 0.8,
        "userNote": "Busy week",
    }
    community_input: dict[str, Any] = {
        "userId": "u-1",
        "postsCount": 2,
        "reactionsGivenCount": 5,
        "challengeContext": {"challengeId": "c-1", "completionRate": 0.5},
        "userQuery": "Need ideas",
    }
    return {
        "meal_system": MEAL_PLANNING_SYSTEM_PROMPT,
        "habit_system": HABIT_COACH_SYSTEM_PROMPT,
        "community_system": COMMUNITY_GUIDE_SYSTEM_PROMPT,
        "educator_lesson_system": EDUCATOR_LESSON_SYSTEM_PROMPT,
        "educator_myth_system": EDUCATOR_MYTH_SYSTEM_PROMPT,
        "meal_prompt": build_meal_planning_prompt(meal_summary),
        "habit_prompt": build_habit_coach_prompt(habit_summary),
        "community_prompt": build_community_guide_prompt(community_input),
        "educator_lesson_prompt": build_lesson_prompt(user_question="What is protein?", thread_context="Beginner Q&A"),
        "educator_myth_prompt": build_myth_correction_prompt(
            community_post_text="Carbs at night are bad", thread_context="Nutrition"
        ),
    }


def test_prompts_match_stored_snapshot() -> None:
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    actual = _sample_prompts()
    assert actual == expected
    # Nullish-coalescing parity with Node mealPlanning.prompt.ts (?? 'balanced wellness').
    empty_goal_prompt = build_meal_planning_prompt({"profile": {"primaryGoal": "", "dietaryPreferences": []}})
    assert "\nUser goal: .\n" in empty_goal_prompt
    none_goal_prompt = build_meal_planning_prompt({"profile": {"primaryGoal": None, "dietaryPreferences": []}})
    assert "\nUser goal: balanced wellness.\n" in none_goal_prompt


@pytest.mark.asyncio
async def test_agent_runtime_capabilities_and_tool_loop() -> None:
    assert [c.agent_id for c in CAPABILITIES] == [
        "steadyai.ask_agent",
        "steadyai.educator_help",
        "steadyai.workout_coach",
        "steadyai.nutrition_coach",
    ]
    assert steady_ai_internal_runtime.supports("steadyai.ask_agent")
    assert not steady_ai_internal_runtime.supports("steadyai.unknown")

    with pytest.raises(ValueError, match="Agent not supported"):
        await steady_ai_internal_runtime.run_agent(
            agent_id="steadyai.unknown",  # type: ignore[arg-type]
            user_id=None,
            input_data={},
            execute=lambda _ctx: _const("never"),
        )

    async def _double(args: dict[str, Any]) -> int:
        return int(args["x"]) * 2

    async def _boom(_args: dict[str, Any]) -> Any:
        raise RuntimeError("tool crashed")

    tools = {
        "double": ToolSpec(name="double", description="Double x", handler=_double),
        "boom": ToolSpec(name="boom", description="Always fails", handler=_boom),
    }
    bad_shape = await dispatch_tool_call("not-a-dict", tools)
    assert bad_shape.ok is False and bad_shape.error == "Malformed tool call payload"

    unknown_tool = await dispatch_tool_call({"id": "1", "name": "nope", "arguments": {}}, tools)
    assert unknown_tool.ok is False and unknown_tool.error == "Unknown tool: nope"

    crashed = await dispatch_tool_call({"id": "2", "name": "boom", "arguments": {}}, tools)
    assert crashed.ok is False and crashed.error == "tool crashed"

    steps = 0

    async def _step(history: list[Any]) -> tuple[str | None, list[Any]]:
        nonlocal steps
        steps += 1
        if steps == 1:
            return None, [{"id": "c1", "name": "double", "arguments": {"x": 21}}]
        return f"answer={history[0].output}", []

    final, hist = await run_tool_loop(step_fn=_step, tools=list(tools.values()), max_iterations=3)
    assert final == "answer=42" and len(hist) == 1

    async def _never_stops(_history: list[Any]) -> tuple[str | None, list[Any]]:
        return None, [{"id": "c", "name": "double", "arguments": {"x": 1}}]

    with pytest.raises(AgentToolLoopError, match="max_iterations=2"):
        await run_tool_loop(step_fn=_never_stops, tools=list(tools.values()), max_iterations=2)

    async def _empty_step(_history: list[Any]) -> tuple[str | None, list[Any]]:
        return None, []

    with pytest.raises(AgentToolLoopError, match="neither final output nor tool calls"):
        await run_tool_loop(step_fn=_empty_step, tools=list(tools.values()), max_iterations=2)


async def _const(value: str) -> str:
    return value


@pytest.mark.asyncio
async def test_three_agents_sanitize_validate_and_fallback() -> None:
    # Meal planner: 3 valid days + unsupportive terms replaced with "steady"
    valid_meal = json.dumps(
        {
            "days": [
                {"day": d, "meals": [{"slot": "breakfast", "name": "Oats", "portion": "1 bowl", "reason": "No guilt or lazy habits"}]}
                for d in (1, 2, 3)
            ],
            "groceryList": [{"item": "oats", "quantity": "1", "category": "grains"}],
            "reasoning": {"approach": "Be strict and perfect", "constraintsApplied": ["3d"], "safetyNote": "Not medical"},
        }
    )
    res_m = await generate_three_day_meal_plan({"profile": {"dietaryPreferences": ["vegan"]}}, llm_client=_fake_client(valid_meal))
    assert "guilt" not in res_m["days"][0]["meals"][0]["reason"].lower()
    assert "steady" in res_m["reasoning"]["approach"]

    # Meal planner: only 2 days -> fallback!
    two_days = json.dumps({"days": [{"day": 1, "meals": []}, {"day": 2, "meals": []}]})
    res_fb = await generate_three_day_meal_plan({"profile": {"dietaryPreferences": ["keto"]}}, llm_client=_fake_client(two_days))
    assert len(res_fb["days"]) == 3
    assert res_fb["days"][0]["meals"][0]["name"] == "keto oatmeal bowl"

    # Habit coach: shaming terms -> "off-track" + days clamp + timeout fallback >= 70%
    valid_habit = json.dumps(
        {
            "weeklyReflection": "Never call yourself lazy or a failure.",
            "habitAdjustment": {"title": "Walk", "action": "10 min", "whyItHelps": "Easy", "difficulty": "moderate", "nextCheckInDays": 99},
        }
    )
    res_h = await generate_weekly_habit_reflection({"totalCheckIns": 5, "completedCheckIns": 4}, llm_client=_fake_client(valid_habit))
    assert "off-track" in res_h["weeklyReflection"]
    assert res_h["habitAdjustment"]["nextCheckInDays"] == 14
    assert res_h["habitAdjustment"]["difficulty"] == "moderate"

    res_h_fb = await generate_weekly_habit_reflection(
        {"totalCheckIns": 10, "completedCheckIns": 8},
        llm_client=_fake_client(LlmError("timeout")),
    )
    assert "80% completion rate" in res_h_fb["weeklyReflection"]

    # Community guide: popularity terms stripped + disallowed peer filtered + fallback sorted peers
    valid_comm = json.dumps(
        {
            "suggestedPosts": [{"title": "Most liked viral win", "contentPrompt": "Share", "reason": "Top user"}],
            "suggestedPeers": [
                {"peerUserId": "intruder", "outreachPrompt": "Hi", "reason": "Bad"},
                {"peerUserId": "p2", "outreachPrompt": "Check likes", "reason": "Support"},
            ],
            "engagementApproach": "Rank followers kindly",
        }
    )
    res_c = await generate_community_guide(
        {"userId": "u1", "availablePeers": [{"peerUserId": "p2"}, {"peerUserId": "p1"}]},
        llm_client=_fake_client(valid_comm),
    )
    assert "viral" not in res_c["suggestedPosts"][0]["title"].lower()
    assert [p["peerUserId"] for p in res_c["suggestedPeers"]] == ["p2"]
    assert "rank" not in res_c["engagementApproach"].lower()

    res_c_fb = await generate_community_guide(
        {"userId": "u1", "availablePeers": [{"peerUserId": "z"}, {"peerUserId": "a"}, {"peerUserId": "m"}, {"peerUserId": "b"}]},
        llm_client=_fake_client("not json"),
    )
    assert [p["peerUserId"] for p in res_c_fb["suggestedPeers"]] == ["a", "b", "m"]


@pytest.mark.asyncio
async def test_educator_truncate_boundaries_and_myth_citations() -> None:
    w249 = " ".join(f"w{i}" for i in range(249))
    w250 = " ".join(f"w{i}" for i in range(250))
    w251 = " ".join(f"w{i}" for i in range(251))

    assert truncate_to_words("", MAX_WORDS) == ""
    assert truncate_to_words(w249, MAX_WORDS) == w249
    assert truncate_to_words(w250, MAX_WORDS) == w250
    trunc251 = truncate_to_words(w251, MAX_WORDS)
    assert trunc251.endswith("...")
    assert len(trunc251[:-3].split(" ")) == 250

    short_lesson, short_count = enforce_constraints("Short clear answer.")
    assert short_lesson == f"Short clear answer. {DISCLAIMER}"
    assert short_count == len(short_lesson.split(" "))

    long_lesson, long_count = enforce_constraints(" ".join(f"x{i}" for i in range(320)))
    assert long_count <= MAX_WORDS
    assert long_lesson.endswith(DISCLAIMER)

    # Myth correction filters invalid URLs and caps at 3
    myth_json = json.dumps(
        {
            "suggestedCorrection": "You are wrong about that myth.",
            "context": "That is false.",
            "citations": [
                {"title": "Bad JS", "url": "javascript:alert(1)"},
                {"title": "C1", "url": "https://example.org/1"},
                {"title": "C2", "url": "http://example.org/2"},
                {"title": "C3", "url": "https://example.org/3"},
                {"title": "C4", "url": "https://example.org/4"},
            ],
        }
    )
    myth = await generate_myth_correction(community_post_text="Carbs bad", llm_client=_fake_client(myth_json))
    assert myth["provider"] == "llm"
    assert len(myth["citations"]) == 3
    assert all(c["url"].startswith(("http://", "https://")) for c in myth["citations"])
    assert "common misconception" in myth["suggestedCorrection"]

    # Lesson via FakeLlm
    lesson = await generate_educator_lesson(user_question="How to sleep better?", llm_client=_fake_client("Keep a regular bedtime."))
    assert lesson["provider"] == "llm"
    assert lesson["evidenceBasis"] == ["sleep regularity and recovery principles"]
    assert not lesson["lesson"].endswith("...")


def test_agent_chat_helpers_and_mcp_user_summary_edge_cases() -> None:
    assert len(compact_prompt("a" * 600)) == 500
    assert extract_focus_topics("Sleep, HIIT & Protein! Go, consistency.") == ["sleep", "hiit", "protein", "consistency"]

    with pytest.raises(AppError, match="Raw health data"):
        generate_mcp_user_summary({"profile": {"userId": "u1"}, "nested": [{"biometrics": {"hr": 60}}]})

    with pytest.raises(AppError, match="Raw health data"):
        generate_mcp_user_summary({"profile": {"userId": "u1"}, "rawHealthData": {}})

    prefs = [f"p-{i:02d}" for i in range(25, 0, -1)]
    out = generate_mcp_user_summary(
        {
            "profile": {"userId": "u1", "dietaryPreferences": ["  Vegan ", "", *prefs]},
            "purchaseHistory": {"totalPurchases": 2, "totalSpentCents": 1005, "topProductIds": [f"i{i}" for i in range(15)]},
            "challengeActivity": {"totalCheckIns": 7, "completedCheckIns": 5, "lastCheckInAt": "bad-date"},
        }
    )
    assert out["purchaseHistory"]["averageOrderValueCents"] == 503
    assert len(out["purchaseHistory"]["topProductIds"]) == 10
    assert len(out["profile"]["dietaryPreferences"]) == 20
    assert out["challengeActivity"]["checkIns"]["completionRate"] == 0.7143
    assert out["challengeActivity"]["checkIns"]["lastCheckInAt"] is None
