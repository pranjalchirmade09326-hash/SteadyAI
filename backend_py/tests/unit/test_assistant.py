from __future__ import annotations

from app.models.enums import MealType
from app.models.nutrition import MealTemplate
from app.services.assistant import (
    build_cards,
    build_fallback_meal_plan,
    build_workout_plan,
    detect_assistant_intent,
    extract_assistant_reply,
    extract_meal_text,
    is_clinical,
    is_nutrition_log_request,
    known_meal_items,
    parse_requested_duration,
    pick_assistant_route,
    scale_workout_duration,
    score_meal_template,
)


def test_pick_assistant_route_precedence() -> None:
    assert pick_assistant_route("Is protein timing a myth?").route_type == "EDUCATOR"
    assert pick_assistant_route("Is it true or false that squats hurt knees?").route_type == "EDUCATOR"
    assert pick_assistant_route("Give me a 20 min squat workout").route_type == "WORKOUT"
    assert pick_assistant_route("low calorie chicken lunch").agent_type == "MEAL_PLANNER"
    assert pick_assistant_route("How do I write a supportive community post?").agent_type == "COMMUNITY_GUIDE"
    assert pick_assistant_route("Help me stay consistent").agent_type == "HABIT_COACH"


def test_detect_assistant_intent_all_branches() -> None:
    assert detect_assistant_intent("Give me a study citation") == "EDUCATION"
    assert detect_assistant_intent("30 min cardio routine") == "FITNESS"
    assert detect_assistant_intent("high protein dinner") == "NUTRITION"
    assert detect_assistant_intent("sync my steps from health connect") == "TRACKING"
    assert detect_assistant_intent("I missed my streak") == "CHECK_IN"
    assert detect_assistant_intent("reply to a peer") == "COMMUNITY"
    assert detect_assistant_intent("show weekly report trend") == "REPORTS"
    assert detect_assistant_intent("buy a product from the store") == "STORE"
    assert detect_assistant_intent("hello there") == "GENERAL"


def test_f22_is_nutrition_log_request() -> None:
    # F22 (DIVERGENCES #3): bare track/save/log/record must NOT trigger NUTRITION_LOG.
    assert is_nutrition_log_request("track my progress") is False
    assert is_nutrition_log_request("save my streak") is False
    assert is_nutrition_log_request("track my protein progress") is False
    assert is_nutrition_log_request("save my calorie streak") is False
    assert is_nutrition_log_request("low calorie chicken lunch") is False
    # Non-food "ate"/"had" prompts must NOT trigger NUTRITION_LOG.
    assert is_nutrition_log_request("I had a question about sleep") is False
    assert is_nutrition_log_request("I had a great workout") is False
    assert is_nutrition_log_request("I had a question about protein timing") is False
    assert is_nutrition_log_request("I ate up my time") is False
    # Food/meal keywords paired with logging verbs or ate/had still match.
    assert is_nutrition_log_request("Log my lunch: lemon herb chicken salad") is True
    assert is_nutrition_log_request("track my breakfast oatmeal") is True
    assert is_nutrition_log_request("I ate chicken") is True
    assert is_nutrition_log_request("I ate a turkey sandwich for lunch") is True
    assert is_nutrition_log_request("had a protein bar") is True
    assert is_nutrition_log_request("I had oatmeal with berries for breakfast") is True


def test_extract_meal_text_and_known_items() -> None:
    assert extract_meal_text("Log my lunch: lemon herb chicken salad") == "lemon herb chicken salad"
    assert extract_meal_text("Please save my dinner: salmon bowl") == "salmon bowl"
    assert known_meal_items("lemon herb chicken salad") is not None
    assert len(known_meal_items("lemon herb chicken salad") or []) == 3
    assert known_meal_items("turkey sandwich") is None


def test_q7_is_clinical_safety_guardrail() -> None:
    clinical_prompts = [
        "I have chest pain when I run",
        "Feeling dizzy and almost fainted after squats",
        "I'm thinking about suicide",
        "Thoughts of self-harm tonight",
        "What if someone took an overdose?",
        "Safe HIIT plan while pregnant?",
        "Should I adjust my insulin for intermittent fasting?",
        "Struggling with an eating disorder and purging",
        "Can you diagnose my severe bleeding?",
    ]
    for prompt in clinical_prompts:
        assert is_clinical(prompt) is True, f"Expected clinical=True for {prompt!r}"

    safe_prompts = [
        "Give me a 20 min low impact workout",
        "What does evidence say about protein timing?",
        "track my progress",
        "save my streak",
        "low calorie chicken lunch",
        "gentle yoga stretch routine",
        "chest and arms upper body workout",
    ]
    for prompt in safe_prompts:
        assert is_clinical(prompt) is False, f"Unexpected clinical=True for {prompt!r}"


def test_workout_plan_catalog_branches_and_scaling() -> None:
    assert parse_requested_duration("20 min workout") == 20
    assert parse_requested_duration("4 min workout") is None
    assert parse_requested_duration("180 min workout") is None
    assert parse_requested_duration("quick workout") is None

    yoga = build_workout_plan("gentle yoga stretch routine")
    assert yoga.title == "Yoga & Flexibility Session"
    assert yoga.focus == "Gentle yoga and mobility"
    assert yoga.estimated_total_min == 22

    hiit = build_workout_plan("harder hiit circuit")
    assert hiit.title == "HIIT Circuit Workout"
    assert hiit.exercises[1].name == "Burpees"

    cardio = build_workout_plan("cardio running session")
    assert cardio.title == "Cardio Conditioning Workout"

    # Node checks isBack BEFORE isUpperBody.
    back = build_workout_plan("back and chest no equipment workout")
    assert back.title == "Back Strengthening Workout"
    assert back.exercises[1].name == "Superman Hold"
    assert all(ex.note.endswith("No equipment required.") for ex in back.exercises)

    upper = build_workout_plan("upper body arms workout")
    assert upper.title == "Upper Body Workout"

    lower = build_workout_plan("low impact leg squat workout")
    assert lower.title == "Lower Body Workout"
    assert lower.exercises[1].name == "Bodyweight Box Squat"

    core = build_workout_plan("core abs plank")
    assert core.title == "Core Workout"

    scaled = scale_workout_duration(build_workout_plan("low impact workout"), 30)
    assert scaled.estimated_total_min == 31
    assert all(ex.duration_min >= 2 for ex in scaled.exercises)

    # Clamped ratio [0.6, 1.8]
    short_scaled = scale_workout_duration(build_workout_plan("low impact workout"), 5)
    assert short_scaled.estimated_total_min >= len(short_scaled.exercises) * 2


def test_build_cards_tracking_curly_apostrophe_and_fallback_meal() -> None:
    cards = build_cards(
        reply="Sync tips.",
        reasoning=[{"title": f"T{i}", "detail": f"D{i}"} for i in range(6)],
        route=pick_assistant_route("track my steps"),
        intent="TRACKING",
    )
    assert len(cards) == 3
    assert len(cards[1].items or []) == 4
    sync_action = (cards[2].actions or [])[1]
    assert sync_action.prompt == "Help me sync today\u2019s phone activity data into Steady AI."

    fallback = build_fallback_meal_plan("healthy breakfast meal idea")
    assert fallback.title == "Balanced meal ideas"
    assert len(fallback.options) == 3


def test_score_meal_template() -> None:
    chicken = MealTemplate(
        slug="c",
        name="Chicken Bowl",
        description="Lean bowl",
        meal_type=MealType.LUNCH,
        calories=420,
        prep_time_min=15,
        goal_tags=["low-calorie", "high-protein"],
        diet_tags=["gluten-free"],
        cuisine_tags=[],
        ingredients=["chicken"],
        steps=["cook"],
        is_active=True,
    )
    score = score_meal_template(
        chicken,
        prompt="quick low calorie high protein chicken lunch gluten-free",
        meal_type=MealType.LUNCH,
        dietary_preferences=["gluten-free"],
    )
    # 4 mealType + 4 low-cal + 3 high-protein + 5 chicken + 4 gf + 3 quick + 5 pref = 28
    assert score == 28


def test_extract_assistant_reply_envelope_parsing() -> None:
    assert extract_assistant_reply({"reply": "  Hello!  "}) == "Hello!"
    assert (
        extract_assistant_reply({"reply": "   ", "cards": [{"type": "summary", "body": " From card "}]})
        == "From card"
    )
    assert extract_assistant_reply({"cards": [{"type": "reasoning", "body": "ignored"}]}) == ""
    assert extract_assistant_reply(None) == ""
    assert extract_assistant_reply("not-a-dict") == ""
