from __future__ import annotations

from app.schemas.store import StoreProductSchema
from app.services.store import (
    build_who_its_for,
    build_who_its_not_for,
    normalize_store_category,
    score_product_for_profile,
    strip_urgency_language,
)


def test_strip_urgency_language_removes_coercive_phrases() -> None:
    raw = "Limited time! Act now on Macro Plan — hurry, don't miss this last chance!"
    cleaned = strip_urgency_language(raw)
    for banned in ("limited time", "act now", "hurry", "don't miss", "last chance"):
        assert banned not in cleaned.lower()
    assert "Macro Plan" in cleaned


def test_score_product_for_profile_matches_node_rules_and_fallback() -> None:
    macro = StoreProductSchema(
        id="p1",
        name="Nutrition Macro Review",
        description="Structured nutrition routine breakdown for habits.",
        price_cents=2900,
        who_its_for=build_who_its_for("Nutrition Macro Review", "Macro breakdown"),
        who_its_not_for=build_who_its_not_for("Nutrition Macro Review", "Macro breakdown"),
    )
    form = StoreProductSchema(
        id="p2",
        name="1:1 Form Check Pack",
        description="Form check pack.",
        price_cents=1900,
        who_its_for=build_who_its_for("1:1 Form Check Pack", "Form check"),
        who_its_not_for=build_who_its_not_for("1:1 Form Check Pack", "Form check"),
    )
    profile = {
        "primaryGoal": "Improve nutrition and consistency",
        "experienceLevel": "beginner",
        "timeAvailability": "20 minutes",
        "dietaryPreferences": ["high-protein"],
    }
    macro_score, macro_expl = score_product_for_profile(macro, profile)
    form_score, form_expl = score_product_for_profile(form, profile)
    assert macro_score == 4
    assert form_score == 1
    assert (
        macro_expl
        == "Optional suggestion: It supports consistency and routine-building. It aligns with your nutrition-focused goal.."
    )
    assert form_expl == "Optional suggestion: It can be used as an optional educational add-on if helpful.."


def test_normalize_store_category() -> None:
    assert normalize_store_category("Wellness Essentials") == "WELLNESS_ESSENTIALS"
    assert normalize_store_category("home fitness gear") == "FITNESS_EQUIPMENT"
    assert normalize_store_category("recovery tools") == "RECOVERY_SELF_CARE"
    assert normalize_store_category("other misc") == "HEALTHY_LIFESTYLE"


def test_agent_chat_context_and_defaults() -> None:
    import asyncio

    from app.services.agent_chat import generate_agent_chat_reply
    from app.services.llm import FakeLlmAdapter, LlmClient

    fake = FakeLlmAdapter(responses=['{"schemaVersion":"v1","days":[],"groceryList":[],"reasoning":{}}'])
    client = LlmClient(default_provider="fake", default_timeout_ms=1000, adapters=[fake])
    asyncio.run(
        generate_agent_chat_reply(
            agent_type="MEAL_PLANNER",
            prompt="Quick lunches",
            llm_client=client,
        )
    )
    assert '"userId":"anonymous"' in fake.calls[0].prompt
    assert '"onboardingCompleted":false' in fake.calls[0].prompt
    assert "User goal: Quick lunches." in fake.calls[0].prompt

    fake2 = FakeLlmAdapter(responses=['{"schemaVersion":"v1","days":[],"groceryList":[],"reasoning":{}}'])
    client2 = LlmClient(default_provider="fake", default_timeout_ms=1000, adapters=[fake2])
    asyncio.run(
        generate_agent_chat_reply(
            agent_type="MEAL_PLANNER",
            prompt="Quick lunches",
            llm_client=client2,
            context={
                "profile": {"primaryGoal": "Strength"},
                "challengeActivity": {"activeChallengeId": None, "participationStatus": None, "checkIns": {}},
                "communityEngagement": {},
            },
        )
    )
    assert "User goal: Strength; Quick lunches." in fake2.calls[0].prompt

    fake3 = FakeLlmAdapter(responses=['{"schemaVersion":"v1","weeklyReflection":"ok","habitAdjustment":{"title":"t","action":"a","whyItHelps":"w","difficulty":"easy","nextCheckInDays":7}}'])
    client3 = LlmClient(default_provider="fake", default_timeout_ms=1000, adapters=[fake3])
    asyncio.run(
        generate_agent_chat_reply(
            agent_type="HABIT_COACH",
            prompt="Busy evenings",
            llm_client=client3,
        )
    )
    assert '"participationStatus":"NOT_ENROLLED"' in fake3.calls[0].prompt
