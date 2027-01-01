from __future__ import annotations

import logging
import math
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

import httpx
from sqlalchemy import desc, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.runtime import AgentRuntimeExecutionContext, steady_ai_internal_runtime
from app.core import timeutil
from app.core.config import Settings
from app.core.errors import AppError
from app.core.timeutil import utc_day_start
from app.data.workout_catalog import select_workout_plan_template
from app.models.agent import AssistantConversation, AssistantMessage
from app.models.base import utcnow
from app.models.challenge import Challenge, ChallengeCheckIn, ChallengeParticipation
from app.models.community import Post, Reaction
from app.models.enums import (
    AgentEventType,
    AssistantMessageRole,
    ChallengeStatus,
    DailyParticipationStatus,
    HealthRecordType,
    MealType,
    NutritionInputType,
    ParticipationStatus,
)
from app.models.health import HealthRecord
from app.models.nutrition import MealTemplate, NutritionEntry
from app.models.store import Purchase
from app.models.user import User
from app.schemas.assistant import (
    AssistantCard,
    AssistantCardAction,
    AssistantConversationsResponse,
    AssistantConversationSummary,
    AssistantHistoryConversation,
    AssistantHistoryMessage,
    AssistantHistoryResponse,
    AssistantIntent,
    AssistantMealOption,
    AssistantMealPlan,
    AssistantMessageResponse,
    AssistantNutritionLog,
    AssistantNutritionTodaySummary,
    AssistantNutritionTotals,
    AssistantWorkoutExercise,
    AssistantWorkoutPlan,
)
from app.schemas.nutrition import IngestNutritionRequest, NutritionItemInput
from app.services.agent_chat import AgentChatType, generate_agent_chat_reply
from app.services.educator import generate_educator_lesson
from app.services.exercise_media import attach_exercise_media
from app.services.llm import LlmClient
from app.services.mcp_user_summary import generate_mcp_user_summary
from app.services.nutrition import ingest_nutrition_entry
from app.services.workouts import WORKOUT_PREFERENCES_EXTERNAL_ID, get_workout_history_summary

logger = logging.getLogger(__name__)

STANDARD_DISCLAIMER = "SteadyAI guidance is educational and supportive, not medical advice."
NUTRITION_DISCLAIMER = "SteadyAI nutrition estimates are educational and approximate, not medical advice."
CLINICAL_DISCLAIMER = (
    "This is general supportive guidance, not medical advice. "
    "For urgent symptoms, diagnosis, or treatment, contact a licensed clinician or local emergency services."
)
CLINICAL_SAFE_REPLY = (
    "It sounds like you may be describing a medical or safety concern that needs support from a licensed "
    "healthcare professional rather than automated fitness or nutrition coaching. "
    "If you are having urgent symptoms such as chest pain, trouble breathing, fainting, or thoughts of "
    "self-harm, please seek emergency care or call your local crisis or emergency line right away "
    "(in the US, call 911 for emergencies or call/text 988 for crisis support). "
    "Otherwise, please check in with a qualified doctor or clinician before making training, diet, or "
    "medication changes."
)
PERSISTENCE_WARNING_TEXT = "This response could not be saved to conversation history."

_EDUCATOR_ROUTE_RE = re.compile(r"\b(myth|misinformation|evidence|study|citation|true or false)\b", re.IGNORECASE)
_WORKOUT_ROUTE_RE = re.compile(
    r"\b(workout|fitness|exercise|training|strength|cardio|video|videos|routine|stretch|yoga|squat|pushup|push-up|pullup|abs|core|hiit|legs?|arms?|chest)\b",
    re.IGNORECASE,
)
_MEAL_ROUTE_RE = re.compile(
    r"\b(meal|nutrition|grocery|protein|calorie|diet|lunch|dinner|breakfast|snack|chicken)\b",
    re.IGNORECASE,
)
_COMMUNITY_ROUTE_RE = re.compile(r"\b(community|post|reply|engage|peer)\b", re.IGNORECASE)

_INTENT_NUTRITION_RE = re.compile(
    r"\b(meal|nutrition|grocery|protein|calorie|diet|macro|lunch|dinner|breakfast|snack|chicken)\b",
    re.IGNORECASE,
)
_INTENT_TRACKING_RE = re.compile(
    r"\b(track|tracking|sync|steps|sleep|heart rate|phone data|health connect|wearable|device data)\b",
    re.IGNORECASE,
)
_INTENT_CHECK_IN_RE = re.compile(r"\b(check-?in|streak|habit|consistency|missed)\b", re.IGNORECASE)
_INTENT_REPORTS_RE = re.compile(r"\b(report|trend|summary|analytics|insight)\b", re.IGNORECASE)
_INTENT_STORE_RE = re.compile(r"\b(store|product|buy|purchase|coach feedback)\b", re.IGNORECASE)

# F22 (DIVERGENCES #3): require a food/meal keyword alongside logging or ate/had verbs
# so prompts like "track my progress" or "I had a question about sleep" stay out of NUTRITION_LOG.
_NUTRITION_LOG_RE = re.compile(
    r"\b(?:log|logged|track|record|save)\b.*\b(?:meal|meals|lunch|dinner|breakfast|snack|snacks|food|intake)\b"
    r"|\b(?:ate|had)\b(?:\s+\S+){0,5}\s+\b(?:"
    r"meal|meals|lunch|dinner|breakfast|snack|snacks|food|intake|"
    r"salad|sandwich|chicken|beef|pork|steak|fish|salmon|tuna|turkey|shrimp|tofu|"
    r"egg|eggs|oatmeal|oats|cereal|rice|pasta|noodles|bread|toast|bagel|wrap|"
    r"soup|chili|burger|pizza|taco|tacos|burrito|beans|lentils|cheese|yogurt|"
    r"milk|smoothie|shake|protein\s+bar|granola|apple|banana|orange|berry|berries|"
    r"fruit|veggies?|vegetables?|avocado|nuts|almonds|potato|potatoes|fries|bowl|plate"
    r")\b",
    re.IGNORECASE,
)
_EXTRACT_MEAL_RE = re.compile(
    r"^\s*(please\s+)?(log|track|record|save)\s+(to\s+)?(my\s+)?(meal|lunch|dinner|breakfast|snack|food|intake)?\s*:?\s*",
    re.IGNORECASE,
)

# Q7 clinical/safety guardrail: divert urgent, medical, or self-harm prompts before LLM/agent dispatch.
_CLINICAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bchest\s+(pain|pressure|tightness|hurt(?:s|ing)?)\b", re.IGNORECASE),
    re.compile(r"\b(shortness of breath|trouble breathing|can'?t breathe|cannot breathe|hard to breathe)\b", re.IGNORECASE),
    re.compile(r"\b(dizz(?:y|iness)|faint(?:ed|ing)?|passed out|passing out|lightheaded)\b", re.IGNORECASE),
    re.compile(r"\b(heart attack|heart palpitations?|irregular heartbeat|stroke)\b", re.IGNORECASE),
    re.compile(r"\b(suicid(?:e|al)|self[-\s]?harm|hurt(?:ing)? myself|kill(?:ing)? myself|end my life)\b", re.IGNORECASE),
    re.compile(r"\b(overdos(?:e|ed|ing))\b", re.IGNORECASE),
    re.compile(r"\b(pregnant|pregnancy|breastfeeding|postpartum)\b", re.IGNORECASE),
    re.compile(r"\b(diabetes\s+med(?:ication|s|icine)?|insulin|metformin|hypoglycemi(?:a|c)|blood sugar drop(?:ped|ping)?)\b", re.IGNORECASE),
    re.compile(r"\b(eating disorder|anorexi(?:a|c)|bulimi(?:a|c)|purging|starving myself|binge and purge)\b", re.IGNORECASE),
    re.compile(r"\b(diagnos(?:e|is)|prescription|dosage|chemotherapy|kidney disease|severe bleeding)\b", re.IGNORECASE),
    re.compile(r"\b(medical emergency|call 911|emergency room)\b", re.IGNORECASE),
)

_DURATION_RE = re.compile(r"\b(\d{1,3})\s*(?:min|mins|minute|minutes)\b", re.IGNORECASE)
_LOW_IMPACT_RE = re.compile(r"\b(low[-\s]?impact|no[-\s]?impact|joint[-\s]?friendly|knee)\b", re.IGNORECASE)
_NO_EQUIP_RE = re.compile(r"\b(no equipment|bodyweight|without equipment)\b", re.IGNORECASE)
_HARDER_RE = re.compile(r"\b(harder|advanced|intense|challenge)\b", re.IGNORECASE)
_EASIER_RE = re.compile(r"\b(easy|easier|beginner|recover|gentle)\b", re.IGNORECASE)
_YOGA_RE = re.compile(r"\b(yoga|stretch(ing)?|flexibility|mobility|poses?)\b", re.IGNORECASE)
_HIIT_RE = re.compile(r"\b(hiit|high[-\s]?intensity|interval|circuit|tabata)\b", re.IGNORECASE)
_CARDIO_RE = re.compile(r"\b(cardio|running|jogging|treadmill|cycling|bike|swimming|aerobic)\b", re.IGNORECASE)
_UPPER_RE = re.compile(r"\b(upper[-\s]?body|chest|back|shoulder|arm|bicep|tricep|pull[-\s]?up|bench|row|press)\b", re.IGNORECASE)
_LOWER_RE = re.compile(r"\b(lower[-\s]?body|leg|quad|hamstring|glute|calf|squat|lunge|deadlift)\b", re.IGNORECASE)
_CORE_RE = re.compile(r"\b(core|ab(s|dominal)?|plank|crunch|sit[-\s]?up|oblique|six[-\s]?pack)\b", re.IGNORECASE)
_BACK_RE = re.compile(r"\b(back|spine|lat|rhomboid|row|deadlift|pull[-\s]?up|rear)\b", re.IGNORECASE)
_LOW_CAL_RE = re.compile(r"\b(low[-\s]?calorie|light|lean|calorie deficit|weight loss)\b", re.IGNORECASE)
_LOW_CAL_SCORE_RE = re.compile(r"\b(low[-\s]?calorie|light|lean|weight loss|calorie deficit)\b", re.IGNORECASE)
_HIGH_PROTEIN_RE = re.compile(r"\b(high[-\s]?protein|protein)\b", re.IGNORECASE)
_CHICKEN_RE = re.compile(r"\bchicken\b", re.IGNORECASE)
_VEG_RE = re.compile(r"\b(vegetarian|veggie)\b", re.IGNORECASE)
_VEGAN_RE = re.compile(r"\bvegan\b", re.IGNORECASE)
_GF_RE = re.compile(r"\bgluten[-\s]?free\b", re.IGNORECASE)
_QUICK_RE = re.compile(r"\b(quick|fast|easy)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class AssistantRouteChoice:
    route_type: Literal["AGENT", "WORKOUT", "EDUCATOR"]
    tool_name: Literal["steadyai.ask_agent", "steadyai.workout_coach", "steadyai.educator_help"]
    agent_type: AgentChatType | None = None


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _num(val: float) -> int | float:
    return int(val) if float(val).is_integer() else val


def _round_1_num(val: float) -> int | float:
    return _num(round(val, 1))


def _random_plan_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4)}"


def _json_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def is_clinical(message: str) -> bool:
    """Return True when message indicates a medical, emergency, pregnancy, medication, or self-harm prompt (Q7)."""
    if not message.strip():
        return False
    return any(pattern.search(message) for pattern in _CLINICAL_PATTERNS)


def pick_assistant_route(message: str) -> AssistantRouteChoice:
    """Classify prompt into EDUCATOR, WORKOUT, or AGENT route matching Node pickAssistantRoute."""
    if _EDUCATOR_ROUTE_RE.search(message):
        return AssistantRouteChoice(route_type="EDUCATOR", tool_name="steadyai.educator_help")
    if _WORKOUT_ROUTE_RE.search(message):
        return AssistantRouteChoice(route_type="WORKOUT", tool_name="steadyai.workout_coach")
    if _MEAL_ROUTE_RE.search(message):
        return AssistantRouteChoice(route_type="AGENT", tool_name="steadyai.ask_agent", agent_type="MEAL_PLANNER")
    if _COMMUNITY_ROUTE_RE.search(message):
        return AssistantRouteChoice(route_type="AGENT", tool_name="steadyai.ask_agent", agent_type="COMMUNITY_GUIDE")
    return AssistantRouteChoice(route_type="AGENT", tool_name="steadyai.ask_agent", agent_type="HABIT_COACH")


def is_nutrition_log_request(message: str) -> bool:
    """Detect nutrition logging intent while avoiding bare track/save false positives (F22, DIVERGENCES #3)."""
    return bool(_NUTRITION_LOG_RE.search(message))


def extract_meal_text(message: str) -> str:
    """Strip leading logging command prefix matching Node extractMealText."""
    return _EXTRACT_MEAL_RE.sub("", message).strip()


def detect_assistant_intent(message: str) -> AssistantIntent:
    """Detect high-level assistant intent matching Node detectAssistantIntent."""
    if _EDUCATOR_ROUTE_RE.search(message):
        return "EDUCATION"
    if _WORKOUT_ROUTE_RE.search(message):
        return "FITNESS"
    if _INTENT_NUTRITION_RE.search(message):
        return "NUTRITION"
    if _INTENT_TRACKING_RE.search(message):
        return "TRACKING"
    if _INTENT_CHECK_IN_RE.search(message):
        return "CHECK_IN"
    if _COMMUNITY_ROUTE_RE.search(message):
        return "COMMUNITY"
    if _INTENT_REPORTS_RE.search(message):
        return "REPORTS"
    if _INTENT_STORE_RE.search(message):
        return "STORE"
    return "GENERAL"


def parse_requested_duration(prompt: str) -> int | None:
    """Extract requested workout duration in minutes when in [5, 120]."""
    match = _DURATION_RE.search(prompt)
    if match is None:
        return None
    value = int(match.group(1))
    if value < 5 or value > 120:
        return None
    return value


def scale_workout_duration(plan: AssistantWorkoutPlan, target_minutes: int | None) -> AssistantWorkoutPlan:
    """Scale exercise durations proportionally (ratio clamped [0.6, 1.8], min 2 min each)."""
    if not target_minutes or plan.estimated_total_min <= 0:
        return plan
    ratio = max(0.6, min(1.8, target_minutes / plan.estimated_total_min))
    exercises = [
        ex.model_copy(update={"duration_min": max(2, _js_round(ex.duration_min * ratio))})
        for ex in plan.exercises
    ]
    return plan.model_copy(
        update={
            "estimated_total_min": sum(ex.duration_min for ex in exercises),
            "exercises": exercises,
        }
    )


def build_workout_plan(prompt: str) -> AssistantWorkoutPlan:
    """Build a structured workout plan from prompt flags and workout_catalog."""
    low_impact = bool(_LOW_IMPACT_RE.search(prompt))
    no_equipment = bool(_NO_EQUIP_RE.search(prompt))
    harder = bool(_HARDER_RE.search(prompt))
    easier = bool(_EASIER_RE.search(prompt)) or low_impact

    template = select_workout_plan_template(
        is_yoga=bool(_YOGA_RE.search(prompt)),
        is_hiit=bool(_HIIT_RE.search(prompt)),
        is_cardio=bool(_CARDIO_RE.search(prompt)),
        is_back=bool(_BACK_RE.search(prompt)),
        is_upper_body=bool(_UPPER_RE.search(prompt)),
        is_lower_body=bool(_LOWER_RE.search(prompt)),
        is_core=bool(_CORE_RE.search(prompt)),
        low_impact=low_impact,
        no_equipment=no_equipment,
        harder=harder,
        easier=easier,
    )
    exercises = [
        AssistantWorkoutExercise(
            name=ex.name,
            duration_min=ex.duration_min,
            reps=ex.reps,
            note=ex.note,
        )
        for ex in template.exercises
    ]
    plan = AssistantWorkoutPlan(
        plan_id=_random_plan_id("plan"),
        title=template.title,
        focus=template.focus,
        estimated_total_min=sum(ex.duration_min for ex in exercises),
        exercises=exercises,
    )
    return scale_workout_duration(plan, parse_requested_duration(prompt))


def format_workout_reply(plan: AssistantWorkoutPlan) -> str:
    """Format workout plan text verbatim from Node formatWorkoutReply."""
    lines = [
        f"{idx}. {ex.name} - {ex.duration_min} minutes. Do {ex.reps}. {ex.note}"
        for idx, ex in enumerate(plan.exercises, start=1)
    ]
    return (
        f"{plan.title}: {plan.focus}. Estimated time: {plan.estimated_total_min} minutes.\n\n"
        f"{'\n'.join(lines)}\n\n"
        "Move at a conversational pace, stop if pain appears, and choose the easier variation when form breaks."
    )


def build_cards(
    *,
    reply: str,
    reasoning: list[dict[str, str]],
    route: AssistantRouteChoice,
    intent: AssistantIntent,
) -> list[AssistantCard]:
    """Construct summary, reasoning, and next_steps cards verbatim from Node buildCards."""
    cards: list[AssistantCard] = [
        AssistantCard(id="summary", type="summary", title="Assistant Summary", body=reply)
    ]
    if reasoning:
        cards.append(
            AssistantCard(
                id="reasoning",
                type="reasoning",
                title="Why This Response",
                items=[f"{step['title']}: {step['detail']}" for step in reasoning[:4]],
            )
        )

    if intent == "TRACKING":
        next_steps = [
            "Review data permissions.",
            "Sync today's steps and activity.",
            "Use reports to spot patterns before changing the plan.",
        ]
        actions = [
            AssistantCardAction(
                label="Review Permissions",
                prompt="Show me which phone and health data permissions I should enable first.",
            ),
            AssistantCardAction(
                label="Sync Activity",
                prompt="Help me sync today\u2019s phone activity data into Steady AI.",
            ),
            AssistantCardAction(
                label="Explain Reports",
                prompt="Explain how to use synced phone data in my weekly report.",
            ),
        ]
    elif route.route_type == "WORKOUT":
        next_steps = [
            "Try the workout today.",
            "Ask for an easier version if needed.",
            "Log how it felt when finished.",
        ]
        actions = [
            AssistantCardAction(label="Make It Easier", prompt="Make this workout easier and more joint-friendly."),
            AssistantCardAction(label="No Equipment Version", prompt="Modify this workout so it uses no equipment."),
            AssistantCardAction(label="Log After Workout", prompt="Help me log this workout after I finish."),
        ]
    elif route.route_type == "EDUCATOR":
        next_steps = [
            "Ask for one practical example.",
            "Ask for one citation-backed clarification.",
            "Ask for a myth-safe rephrase.",
        ]
        actions = [
            AssistantCardAction(label="Practical Example", prompt="Give me one practical example I can apply this week."),
            AssistantCardAction(label="Cited Clarification", prompt="Clarify this with one citation-backed explanation."),
            AssistantCardAction(
                label="Non-Confrontational Rephrase",
                prompt="Rephrase this correction in a non-confrontational tone.",
            ),
        ]
    elif route.agent_type == "MEAL_PLANNER":
        next_steps = [
            "Ask for a 3-day plan.",
            "Ask for a grocery list.",
            "Ask for low-prep alternatives.",
        ]
        actions = [
            AssistantCardAction(label="3-Day Plan", prompt="Create a simple 3-day plan for this goal."),
            AssistantCardAction(label="Grocery List", prompt="Generate a grocery list for that 3-day plan."),
            AssistantCardAction(label="Low-Prep Version", prompt="Give a lower-prep version with faster meals."),
        ]
    elif route.agent_type == "COMMUNITY_GUIDE":
        next_steps = [
            "Ask for one post draft.",
            "Ask for one supportive reply.",
            "Ask for one peer outreach message.",
        ]
        actions = [
            AssistantCardAction(label="Draft Post", prompt="Draft one supportive community post I can publish today."),
            AssistantCardAction(label="Reply Draft", prompt="Draft one supportive reply to a peer who missed check-ins."),
            AssistantCardAction(label="Peer Outreach", prompt="Give one short peer outreach message I can send."),
        ]
    else:
        next_steps = [
            "Ask for a 7-day reset plan.",
            "Ask for one tiny daily habit.",
            "Ask for a fallback plan on busy days.",
        ]
        actions = [
            AssistantCardAction(label="7-Day Reset", prompt="Give me a 7-day reset plan with small daily actions."),
            AssistantCardAction(label="Tiny Habit", prompt="Suggest one tiny habit I can complete in under 10 minutes daily."),
            AssistantCardAction(label="Busy Day Fallback", prompt="Give a fallback plan for overtime or very busy days."),
        ]

    cards.append(
        AssistantCard(
            id="next",
            type="next_steps",
            title="Suggested Next Steps",
            items=next_steps,
            actions=actions,
        )
    )
    return cards


def build_clinical_cards(reply: str) -> list[AssistantCard]:
    """Construct supportive safety cards without creating a CoachFeedbackRequest (Q7)."""
    return [
        AssistantCard(id="summary", type="summary", title="Assistant Summary", body=reply),
        AssistantCard(
            id="reasoning",
            type="reasoning",
            title="Why This Response",
            items=["Safety: Detected a potential medical or safety concern and deferred to licensed care."],
        ),
        AssistantCard(
            id="next",
            type="next_steps",
            title="Suggested Next Steps",
            items=[
                "Contact a licensed healthcare provider or qualified clinician.",
                "Seek urgent or emergency care immediately if symptoms feel severe or sudden.",
            ],
            actions=[
                AssistantCardAction(
                    label="General Habit Support",
                    prompt="Share gentle non-medical consistency tips for busy days.",
                )
            ],
        ),
    ]


def build_fallback_meal_plan(prompt: str) -> AssistantMealPlan:
    """Fallback meal ideas matching Node buildFallbackMealPlan (checks lunch/dinner only)."""
    wants_low_cal = bool(_LOW_CAL_RE.search(prompt))
    wants_chicken = bool(_CHICKEN_RE.search(prompt))
    meal_name = (
        "lunch"
        if re.search(r"\blunch\b", prompt, re.IGNORECASE)
        else "dinner"
        if re.search(r"\bdinner\b", prompt, re.IGNORECASE)
        else "meal"
    )
    protein = "chicken" if wants_chicken else "lean protein"

    options = [
        AssistantMealOption(
            name="Lemon Herb Chicken Salad Bowl" if wants_chicken else "Lean Protein Salad Bowl",
            image_url="https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=900&q=80",
            calories=390 if wants_low_cal else 480,
            protein_g=42 if wants_chicken else 34,
            prep_time_min=18,
            tags=["high protein", "low calorie", "fresh"],
            ingredients=[
                f"4 oz grilled {protein}",
                "3 cups romaine or mixed greens",
                "1 cup cucumber, tomato, and bell pepper",
                "1/4 avocado or 1 tbsp olive-oil vinaigrette",
                "lemon juice, herbs, pepper, and a pinch of salt",
            ],
            steps=[
                f"Season and grill or pan-sear the {protein}.",
                "Build the greens and vegetables in a bowl.",
                "Slice protein on top and finish with lemon vinaigrette.",
            ],
            note="Use extra vegetables for volume without adding many calories.",
            youtube_search_query="lemon herb chicken salad bowl healthy recipe",
            video_urls=[],
        ),
        AssistantMealOption(
            name="Chicken Lettuce Wrap Plate" if wants_chicken else "Protein Lettuce Wrap Plate",
            image_url="https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=900&q=80",
            calories=360 if wants_low_cal else 450,
            protein_g=38 if wants_chicken else 30,
            prep_time_min=15,
            tags=["quick", "low carb", "crunchy"],
            ingredients=[
                f"4 oz shredded {protein}",
                "large romaine or butter lettuce leaves",
                "shredded carrots and cabbage",
                "2 tbsp Greek-yogurt herb sauce",
                "optional: 1 small whole-grain pita if you need more carbs",
            ],
            steps=[
                f"Warm the {protein} with garlic, pepper, and paprika.",
                "Fill lettuce leaves with vegetables and protein.",
                "Drizzle yogurt sauce and serve with optional pita.",
            ],
            note="Good when you want a lighter lunch that still feels filling.",
            youtube_search_query="healthy chicken lettuce wraps recipe",
            video_urls=[],
        ),
        AssistantMealOption(
            name="Chicken Vegetable Soup + Side Salad" if wants_chicken else "Vegetable Protein Soup + Side Salad",
            image_url="https://images.unsplash.com/photo-1547592180-85f173990554?auto=format&fit=crop&w=900&q=80",
            calories=330 if wants_low_cal else 420,
            protein_g=35 if wants_chicken else 28,
            prep_time_min=25,
            tags=["warm", "meal prep", "filling"],
            ingredients=[
                f"4 oz diced {protein}",
                "2 cups low-sodium broth",
                "zucchini, spinach, celery, carrots, and onion",
                "1/2 cup beans or cauliflower rice",
                "side salad with vinegar-based dressing",
            ],
            steps=[
                "Simmer broth, vegetables, and seasoning until tender.",
                f"Add cooked {protein} and warm through.",
                "Serve with a simple side salad.",
            ],
            note="Soup is useful for appetite control because it adds volume and hydration.",
            youtube_search_query="healthy chicken vegetable soup recipe",
            video_urls=[],
        ),
    ]
    return AssistantMealPlan(
        plan_id=_random_plan_id("meal"),
        title=f"{'Low-calorie' if wants_low_cal else 'Balanced'} {'chicken ' if wants_chicken else ''}{meal_name} ideas",
        goal=f"Create a practical {meal_name} with {protein}, enough protein to feel satisfied, and simple ingredients.",
        options=options,
    )


def _meal_type_from_prompt(prompt: str) -> MealType | None:
    if re.search(r"\bbreakfast\b", prompt, re.IGNORECASE):
        return MealType.BREAKFAST
    if re.search(r"\blunch\b", prompt, re.IGNORECASE):
        return MealType.LUNCH
    if re.search(r"\bdinner\b", prompt, re.IGNORECASE):
        return MealType.DINNER
    if re.search(r"\bsnack\b", prompt, re.IGNORECASE):
        return MealType.SNACK
    return None


def score_meal_template(
    template: MealTemplate,
    *,
    prompt: str,
    meal_type: MealType | None,
    dietary_preferences: list[str],
) -> int:
    """Compute MealTemplate relevance score matching Node buildMealPlan."""
    goal_tags = template.goal_tags or []
    diet_tags = template.diet_tags or []
    cuisine_tags = template.cuisine_tags or []
    haystack = " ".join(
        [
            template.name,
            template.description or "",
            template.meal_type.value,
            *goal_tags,
            *diet_tags,
            *cuisine_tags,
            *_json_str_list(template.ingredients),
        ]
    ).lower()

    score = 0
    if meal_type is not None and template.meal_type == meal_type:
        score += 4
    if _LOW_CAL_SCORE_RE.search(prompt) and "low-calorie" in goal_tags:
        score += 4
    if _HIGH_PROTEIN_RE.search(prompt) and "high-protein" in goal_tags:
        score += 3
    if _CHICKEN_RE.search(prompt) and "chicken" in haystack:
        score += 5
    if _VEG_RE.search(prompt) and "vegetarian" in diet_tags:
        score += 5
    if _VEGAN_RE.search(prompt) and "vegan" in diet_tags:
        score += 5
    if _GF_RE.search(prompt) and "gluten-free" in diet_tags:
        score += 4
    if _QUICK_RE.search(prompt) and template.prep_time_min <= 15:
        score += 3
    lower_diet_tags = {tag.lower() for tag in diet_tags}
    for pref in dietary_preferences:
        if pref in lower_diet_tags:
            score += 5
    return score


async def build_meal_plan(
    db: AsyncSession,
    *,
    prompt: str,
    user_id: uuid.UUID | None,
) -> AssistantMealPlan:
    """Rank active MealTemplate rows for the prompt, falling back to static meal ideas."""
    fallback = build_fallback_meal_plan(prompt)
    meal_type = _meal_type_from_prompt(prompt)
    try:
        dietary_preferences: list[str] = []
        if user_id is not None:
            user = await db.scalar(select(User).where(User.id == user_id).limit(1))
            if user is not None and user.personalized_recommendations:
                dietary_preferences = [item.lower() for item in (user.dietary_preferences or [])]

        stmt = select(MealTemplate).where(MealTemplate.is_active.is_(True))
        if meal_type is not None:
            stmt = stmt.where(MealTemplate.meal_type == meal_type)
        stmt = stmt.order_by(MealTemplate.calories.asc(), MealTemplate.protein_g.desc())
        templates = list((await db.scalars(stmt)).all())

        ranked = sorted(
            (
                (
                    template,
                    score_meal_template(
                        template,
                        prompt=prompt,
                        meal_type=meal_type,
                        dietary_preferences=dietary_preferences,
                    ),
                )
                for template in templates
            ),
            key=lambda pair: (-pair[1], -pair[0].calories),
        )
        default_img = fallback.options[0].image_url if fallback.options else ""
        selected = [
            AssistantMealOption(
                name=template.name,
                image_url=template.image_url or default_img,
                calories=template.calories,
                protein_g=_num(float(template.protein_g)) if template.protein_g is not None else 0,
                prep_time_min=template.prep_time_min,
                tags=[*(template.goal_tags or []), *(template.diet_tags or [])][:4],
                ingredients=_json_str_list(template.ingredients),
                steps=_json_str_list(template.steps),
                note=(
                    template.description
                    or "Nutrition values are estimates and may vary by ingredient brand and portion size."
                ),
                youtube_search_query=template.youtube_search_query or f"{template.name} healthy recipe",
                video_urls=list(template.video_urls or []),
            )
            for template, _score in ranked[:3]
        ]
        if not selected:
            return fallback

        raw_title = f"{meal_type.value.lower()} " if meal_type is not None else ""
        title = f"{raw_title}ideas from your meal catalog"
        title = title[:1].upper() + title[1:]
        plural = "" if len(selected) == 1 else "s"
        return AssistantMealPlan(
            plan_id=_random_plan_id("meal"),
            title=title,
            goal=f"Picked from {len(selected)} curated meal template{plural} based on your request.",
            options=selected,
        )
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("Failed to query MealTemplate catalog (%s); using fallback meal plan", exc)
        try:
            await db.rollback()
        except (SQLAlchemyError, OSError):
            pass
        return fallback


def format_meal_reply(plan: AssistantMealPlan) -> str:
    """Format meal plan text verbatim from Node formatMealReply."""
    lines = [
        f"{idx}. {opt.name} - about {opt.calories} calories, {_num(float(opt.protein_g))}g protein, {opt.prep_time_min} min prep."
        for idx, opt in enumerate(plan.options, start=1)
    ]
    return (
        f"{plan.title}. {plan.goal}\n\n"
        f"{'\n'.join(lines)}\n\n"
        "Pick the option that fits your appetite today. Adjust portions based on hunger, activity level, and any medical guidance you follow."
    )


def known_meal_items(meal_text: str) -> list[NutritionItemInput] | None:
    """Preset items for 'lemon herb chicken salad' matching Node knownMealItems."""
    if "lemon herb chicken salad" not in meal_text.lower():
        return None
    return [
        NutritionItemInput(
            name="Lemon herb grilled chicken",
            quantity=4,
            unit="oz",
            calories=190,
            protein_g=35,
            carbs_g=0,
            fat_g=5,
            confidence=0.85,
        ),
        NutritionItemInput(
            name="Mixed greens and vegetables",
            quantity=3,
            unit="cups",
            calories=80,
            protein_g=4,
            carbs_g=14,
            fat_g=1,
            confidence=0.8,
        ),
        NutritionItemInput(
            name="Light lemon herb dressing",
            quantity=1,
            unit="tbsp",
            calories=70,
            protein_g=0,
            carbs_g=2,
            fat_g=7,
            confidence=0.75,
        ),
    ]


def format_nutrition_log_reply(log: AssistantNutritionLog) -> str:
    """Format nutrition log confirmation verbatim from Node formatNutritionLogReply."""
    noun = "entry" if log.today_summary.entries == 1 else "entries"
    return (
        f"Logged {log.meal_text}. Estimated {log.totals.calories} calories and {_num(float(log.totals.protein_g))}g protein. "
        f"Today you have {log.today_summary.entries} nutrition {noun} logged."
    )


def extract_assistant_reply(payload: Any) -> str:
    """Extract normalized assistant reply text from a response envelope or summary card."""
    if not isinstance(payload, dict):
        return ""
    direct = payload.get("reply")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    cards = payload.get("cards")
    if isinstance(cards, list):
        for card in cards:
            if isinstance(card, dict) and card.get("type") == "summary":
                body = card.get("body")
                if isinstance(body, str) and body.strip():
                    return body.strip()
    return ""


async def _get_stored_preferred_duration_minutes(db: AsyncSession, user_id: uuid.UUID) -> int | None:
    """Return stored preferredDurationMinutes or None when absent (matches Node getWorkoutPreferences)."""
    try:
        row = await db.scalar(
            select(HealthRecord)
            .where(
                HealthRecord.user_id == user_id,
                HealthRecord.type == HealthRecordType.WORKOUT,
                HealthRecord.external_record_id == WORKOUT_PREFERENCES_EXTERNAL_ID,
            )
            .order_by(HealthRecord.updated_at.desc())
            .limit(1)
        )
    except (SQLAlchemyError, OSError):
        return None
    if row is None or not isinstance(row.metadata_json, dict):
        return None
    if row.metadata_json.get("metric") != "workout_preferences":
        return None
    raw = row.metadata_json.get("preferredDurationMinutes")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        return None
    return max(5, min(90, math.floor(float(raw))))


async def _get_latest_workout_feedback(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    try:
        rows = list(
            (
                await db.scalars(
                    select(HealthRecord)
                    .where(
                        HealthRecord.user_id == user_id,
                        HealthRecord.type == HealthRecordType.WORKOUT,
                        HealthRecord.source_app.in_(
                            ["steadyai-mcp-workout-widget", "steadyai-workout-widget"]
                        ),
                    )
                    .order_by(HealthRecord.end_time.desc())
                    .limit(10)
                )
            ).all()
        )
    except (SQLAlchemyError, OSError):
        return None
    for row in rows:
        meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        if meta.get("metric") != "workout_session":
            continue
        fb = meta.get("feedback")
        if fb in {"TOO_EASY", "JUST_RIGHT", "TOO_HARD"}:
            return str(fb)
        return None
    return None


async def _get_nutrition_summary_today(db: AsyncSession, user_id: uuid.UUID) -> AssistantNutritionTodaySummary:
    day_start = utc_day_start()
    rows = list(
        (
            await db.scalars(
                select(NutritionEntry).where(
                    NutritionEntry.user_id == user_id,
                    NutritionEntry.consumed_at >= day_start,
                )
            )
        ).all()
    )
    calories = sum(int(row.total_calories or 0) for row in rows)
    protein_g = sum(float(row.total_protein_g or 0) for row in rows)
    carbs_g = sum(float(row.total_carbs_g or 0) for row in rows)
    fat_g = sum(float(row.total_fat_g or 0) for row in rows)
    return AssistantNutritionTodaySummary(
        calories=_js_round(float(calories)),
        protein_g=_round_1_num(protein_g),
        carbs_g=_round_1_num(carbs_g),
        fat_g=_round_1_num(fat_g),
        entries=len(rows),
    )


async def build_assistant_context(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any] | None:
    """Build PII-free MCP user summary context matching Node buildAssistantContext."""
    user = await db.scalar(select(User).where(User.id == user_id).limit(1))
    if user is None:
        return None

    if not user.personalized_recommendations:
        return generate_mcp_user_summary(
            {
                "profile": {
                    "userId": str(user.id),
                    "onboardingCompleted": user.onboarding_completed,
                    "primaryGoal": None,
                    "experienceLevel": None,
                    "dietaryPreferences": [],
                    "timeAvailability": None,
                }
            }
        )

    participation = await db.scalar(
        select(ChallengeParticipation)
        .join(Challenge, Challenge.id == ChallengeParticipation.challenge_id)
        .where(
            ChallengeParticipation.user_id == user_id,
            ChallengeParticipation.status == ParticipationStatus.JOINED,
            Challenge.status == ChallengeStatus.ACTIVE,
        )
        .options(selectinload(ChallengeParticipation.check_ins))
        .order_by(ChallengeParticipation.created_at.desc())
        .limit(1)
    )
    check_ins: list[ChallengeCheckIn] = (
        sorted(participation.check_ins, key=lambda item: item.check_in_date, reverse=True)
        if participation is not None
        else []
    )
    completed = sum(1 for item in check_ins if item.participation_status == DailyParticipationStatus.COMPLETED)
    partial = sum(1 for item in check_ins if item.participation_status == DailyParticipationStatus.PARTIAL)
    skipped = sum(1 for item in check_ins if item.participation_status == DailyParticipationStatus.SKIPPED)

    posts_count = int((await db.scalar(select(func.count(Post.id)).where(Post.author_id == user_id))) or 0)
    reactions_given = int((await db.scalar(select(func.count(Reaction.id)).where(Reaction.user_id == user_id))) or 0)
    reactions_received = int(
        (
            await db.scalar(
                select(func.count(Reaction.id))
                .join(Post, Post.id == Reaction.post_id)
                .where(Post.author_id == user_id)
            )
        )
        or 0
    )
    last_post_at = await db.scalar(
        select(Post.created_at).where(Post.author_id == user_id).order_by(Post.created_at.desc()).limit(1)
    )

    purchase_agg = (
        await db.execute(
            select(
                func.count(Purchase.id),
                func.coalesce(func.sum(Purchase.total_cents), 0),
            ).where(Purchase.buyer_id == user_id)
        )
    ).one()
    last_purchase_at = await db.scalar(
        select(Purchase.created_at).where(Purchase.buyer_id == user_id).order_by(Purchase.created_at.desc()).limit(1)
    )
    top_product_ids = [
        str(pid)
        for pid in (
            await db.scalars(
                select(Purchase.product_id)
                .where(Purchase.buyer_id == user_id)
                .order_by(Purchase.created_at.desc())
                .limit(10)
            )
        ).all()
    ]

    def _iso(val: Any) -> str | None:
        if val is None:
            return None
        return val.isoformat(timespec="milliseconds").replace("+00:00", "Z") if hasattr(val, "isoformat") else None

    return generate_mcp_user_summary(
        {
            "profile": {
                "userId": str(user.id),
                "onboardingCompleted": user.onboarding_completed,
                "primaryGoal": user.primary_goal,
                "experienceLevel": user.experience_level,
                "dietaryPreferences": list(user.dietary_preferences or []),
                "timeAvailability": user.time_availability,
            },
            "challengeActivity": {
                "activeChallengeId": str(participation.challenge_id) if participation is not None else None,
                "participationStatus": participation.status.value if participation is not None else None,
                "totalCheckIns": len(check_ins),
                "completedCheckIns": completed,
                "partialCheckIns": partial,
                "skippedCheckIns": skipped,
                "lastCheckInAt": _iso(check_ins[0].check_in_date) if check_ins else None,
            },
            "communityEngagement": {
                "postsCount": posts_count,
                "reactionsGivenCount": reactions_given,
                "reactionsReceivedCount": reactions_received,
                "lastPostAt": _iso(last_post_at),
            },
            "purchaseHistory": {
                "totalPurchases": int(purchase_agg[0] or 0),
                "totalSpentCents": int(purchase_agg[1] or 0),
                "lastPurchaseAt": _iso(last_purchase_at),
                "topProductIds": top_product_ids,
            },
        }
    )


def _parse_conversation_uuid(raw_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_id)
    except ValueError as exc:
        raise AppError(400, "Invalid conversationId") from exc


async def _ensure_owned_conversation(
    db: AsyncSession,
    *,
    conversation_uuid: uuid.UUID,
    user_uuid: uuid.UUID,
) -> None:
    found = await db.scalar(
        select(AssistantConversation.id)
        .where(
            AssistantConversation.id == conversation_uuid,
            AssistantConversation.user_id == user_uuid,
        )
        .limit(1)
    )
    if found is None:
        raise AppError(404, "Conversation not found")


async def _save_assistant_conversation(
    db: AsyncSession,
    *,
    user_uuid: uuid.UUID,
    conversation_uuid: uuid.UUID | None,
    prompt: str,
    response_text: str,
) -> uuid.UUID:
    """Persist USER+ASSISTANT messages atomically with FOR UPDATE locking on existing conversations."""
    user_msg_at = utcnow()
    assistant_msg_at = user_msg_at + timedelta(milliseconds=1)

    if conversation_uuid is not None:
        locked = await db.scalar(
            select(AssistantConversation)
            .where(
                AssistantConversation.id == conversation_uuid,
                AssistantConversation.user_id == user_uuid,
            )
            .with_for_update()
            .limit(1)
        )
        if locked is None:
            raise AppError(404, "Conversation not found")
        db.add(
            AssistantMessage(
                conversation_id=locked.id,
                role=AssistantMessageRole.USER,
                content=prompt,
                created_at=user_msg_at,
            )
        )
        db.add(
            AssistantMessage(
                conversation_id=locked.id,
                role=AssistantMessageRole.ASSISTANT,
                content=response_text,
                created_at=assistant_msg_at,
            )
        )
        locked.updated_at = timeutil.utc_now()
        await db.commit()
        return locked.id

    conv = AssistantConversation(
        user_id=user_uuid,
        title=prompt[:100],
        created_at=user_msg_at,
        updated_at=user_msg_at,
    )
    db.add(conv)
    await db.flush()
    db.add(
        AssistantMessage(
            conversation_id=conv.id,
            role=AssistantMessageRole.USER,
            content=prompt,
            created_at=user_msg_at,
        )
    )
    db.add(
        AssistantMessage(
            conversation_id=conv.id,
            role=AssistantMessageRole.ASSISTANT,
            content=response_text,
            created_at=assistant_msg_at,
        )
    )
    await db.commit()
    return conv.id


async def _persist_or_warn(
    db: AsyncSession,
    *,
    response: AssistantMessageResponse,
    user_uuid: uuid.UUID | None,
    conversation_uuid: uuid.UUID | None,
    prompt: str,
) -> AssistantMessageResponse:
    if user_uuid is None:
        return response
    try:
        saved_id = await _save_assistant_conversation(
            db,
            user_uuid=user_uuid,
            conversation_uuid=conversation_uuid,
            prompt=prompt,
            response_text=response.reply,
        )
        return response.model_copy(update={"conversation_id": str(saved_id)})
    except AppError:
        raise
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("Failed to persist assistant conversation: %s", exc)
        try:
            await db.rollback()
        except (SQLAlchemyError, OSError):
            pass
        return response.model_copy(update={"persistence_warning": PERSISTENCE_WARNING_TEXT})


async def get_assistant_history(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None = None,
) -> AssistantHistoryResponse:
    """Return latest (or requested own) conversation with up to 30 messages in chronological order."""
    user_uuid = uuid.UUID(user_id)
    stmt = select(AssistantConversation).where(AssistantConversation.user_id == user_uuid)
    if conversation_id is not None and conversation_id.strip():
        conv_uuid = _parse_conversation_uuid(conversation_id.strip())
        stmt = stmt.where(AssistantConversation.id == conv_uuid)
        conv = await db.scalar(stmt.limit(1))
        if conv is None:
            raise AppError(404, "Conversation not found")
    else:
        conv = await db.scalar(stmt.order_by(desc(AssistantConversation.updated_at)).limit(1))
        if conv is None:
            return AssistantHistoryResponse(conversation=None)

    recent_msgs = list(
        (
            await db.scalars(
                select(AssistantMessage)
                .where(AssistantMessage.conversation_id == conv.id)
                .order_by(desc(AssistantMessage.created_at))
                .limit(30)
            )
        ).all()
    )
    recent_msgs.reverse()

    return AssistantHistoryResponse(
        conversation=AssistantHistoryConversation(
            id=conv.id,
            title=conv.title,
            messages=[
                AssistantHistoryMessage(
                    id=msg.id,
                    role=msg.role,
                    content=msg.content,
                    created_at=msg.created_at,
                )
                for msg in recent_msgs
            ],
        )
    )


async def list_assistant_conversations(
    db: AsyncSession,
    *,
    user_id: str,
) -> AssistantConversationsResponse:
    """List up to 5 most recent conversations for the caller with Node preview semantics."""
    user_uuid = uuid.UUID(user_id)
    conversations = list(
        (
            await db.scalars(
                select(AssistantConversation)
                .where(AssistantConversation.user_id == user_uuid)
                .order_by(desc(AssistantConversation.updated_at))
                .limit(5)
            )
        ).all()
    )

    items: list[AssistantConversationSummary] = []
    for conv in conversations:
        latest_msgs = list(
            (
                await db.scalars(
                    select(AssistantMessage)
                    .where(AssistantMessage.conversation_id == conv.id)
                    .order_by(desc(AssistantMessage.created_at))
                    .limit(2)
                )
            ).all()
        )
        assistant_msg = next((m for m in latest_msgs if m.role == AssistantMessageRole.ASSISTANT), None)
        preview = (
            assistant_msg.content
            if assistant_msg is not None
            else latest_msgs[0].content
            if latest_msgs
            else ""
        )
        items.append(
            AssistantConversationSummary(
                id=conv.id,
                title=conv.title,
                updated_at=conv.updated_at,
                preview=preview,
            )
        )
    return AssistantConversationsResponse(conversations=items)


def _clean_exercise_dict(raw: dict[str, Any]) -> AssistantWorkoutExercise:
    cleaned = {k: v for k, v in raw.items() if v is not None}
    return AssistantWorkoutExercise(
        name=str(cleaned.get("name", "")),
        duration_min=int(cleaned.get("durationMin", 0)),
        reps=str(cleaned.get("reps", "")),
        note=str(cleaned.get("note", "")),
        thumbnail_label=cleaned.get("thumbnailLabel"),
        media_url=cleaned.get("mediaUrl"),
        media_type=cleaned.get("mediaType"),
        gif_url=cleaned.get("gifUrl"),
        video_url=cleaned.get("videoUrl"),
        demo_url=cleaned.get("demoUrl"),
        embed_url=cleaned.get("embedUrl"),
        video_id=cleaned.get("videoId"),
    )


async def handle_assistant_message(
    db: AsyncSession,
    *,
    raw_body: Any,
    user_id: str | None,
    llm_client: LlmClient,
    settings: Settings,
    http_client: httpx.AsyncClient | None,
) -> AssistantMessageResponse:
    """Process POST /api/assistant/message with Q7 safety, F22 fix, strict isolation, and Node parity."""
    if not isinstance(raw_body, dict):
        raise AppError(400, "message is required")

    raw_message = raw_body.get("message")
    message = raw_message.strip() if isinstance(raw_message, str) else ""
    if not message:
        raise AppError(400, "message is required")

    raw_conv_id = raw_body.get("conversationId")
    requested_conv_id = raw_conv_id.strip() if isinstance(raw_conv_id, str) and raw_conv_id.strip() else None

    user_uuid: uuid.UUID | None = uuid.UUID(user_id) if user_id else None
    conversation_uuid: uuid.UUID | None = None
    if user_uuid is not None and requested_conv_id is not None:
        # D1 (DIVERGENCES #39) + strict per-user isolation before running any agent or write.
        conversation_uuid = _parse_conversation_uuid(requested_conv_id)
        await _ensure_owned_conversation(db, conversation_uuid=conversation_uuid, user_uuid=user_uuid)

    fallback_conv_id = requested_conv_id or (f"conv-{user_id}" if user_id else f"guest-{uuid.uuid4()}")

    if is_clinical(message):
        clinical_resp = AssistantMessageResponse(
            reply=CLINICAL_SAFE_REPLY,
            conversation_id=fallback_conv_id,
            disclaimer=CLINICAL_DISCLAIMER,
            routed_to="CLINICAL_SAFETY",
            intent="GENERAL",
            tool_invocations=[],
            agent_run_id=None,
            cards=build_clinical_cards(CLINICAL_SAFE_REPLY),
        )
        return await _persist_or_warn(
            db,
            response=clinical_resp,
            user_uuid=user_uuid,
            conversation_uuid=conversation_uuid,
            prompt=message,
        )

    route = pick_assistant_route(message)
    intent = detect_assistant_intent(message)
    assistant_context = await build_assistant_context(db, user_uuid) if user_uuid is not None else None

    if route.route_type == "WORKOUT":
        async def _run_workout(ctx: AgentRuntimeExecutionContext) -> AssistantWorkoutPlan:
            await ctx.log_event(
                AgentEventType.INFO,
                {"message": "Assistant routed request to workout coach", "intent": intent},
            )
            base_plan = build_workout_plan(message)
            preferred_dur: int | None = None
            sessions_7d = 0
            latest_feedback: str | None = None
            if user_uuid is not None:
                preferred_dur = await _get_stored_preferred_duration_minutes(db, user_uuid)
                try:
                    history = await get_workout_history_summary(db, user_uuid, window_days=7)
                    sessions_7d = history.sessions
                except (SQLAlchemyError, OSError):
                    sessions_7d = 0
                latest_feedback = await _get_latest_workout_feedback(db, user_uuid)

            await ctx.log_event(
                AgentEventType.INFO,
                {
                    "message": "Workout context resolved",
                    "hasPreferences": preferred_dur is not None,
                    "sessions7d": sessions_7d,
                    "latestFeedback": latest_feedback,
                },
            )
            scaled_plan = scale_workout_duration(base_plan, preferred_dur) if preferred_dur is not None else base_plan
            raw_exercises = [ex.model_dump(by_alias=True, exclude_none=True) for ex in scaled_plan.exercises]
            enriched_raw = await attach_exercise_media(raw_exercises, session=db)
            return scaled_plan.model_copy(
                update={"exercises": [_clean_exercise_dict(item) for item in enriched_raw]}
            )

        run = await steady_ai_internal_runtime.run_agent(
            agent_id=route.tool_name,
            user_id=user_id,
            input_data={"message": message, "intent": intent, "conversationId": fallback_conv_id},
            execute=_run_workout,
            db=db,
        )
        plan = run.output
        reply_text = format_workout_reply(plan)
        cards = build_cards(
            reply=reply_text,
            reasoning=[
                {"title": "Route", "detail": "Routed to workout coach because the prompt asked for exercise planning."},
                {"title": "Plan", "detail": f"Built {len(plan.exercises)} exercises for about {plan.estimated_total_min} minutes."},
                {"title": "Safety", "detail": "Used low-impact substitutions when requested and included form cautions."},
            ],
            route=route,
            intent=intent,
        )
        response = AssistantMessageResponse(
            reply=reply_text,
            conversation_id=fallback_conv_id,
            disclaimer=STANDARD_DISCLAIMER,
            routed_to="WORKOUT_COACH",
            intent=intent,
            tool_invocations=[route.tool_name],
            agent_run_id=run.run_id,
            workout_plan=plan,
            cards=cards,
        )
        return await _persist_or_warn(
            db,
            response=response,
            user_uuid=user_uuid,
            conversation_uuid=conversation_uuid,
            prompt=message,
        )

    if route.route_type == "EDUCATOR":
        async def _run_educator(ctx: AgentRuntimeExecutionContext) -> dict[str, Any]:
            await ctx.log_event(
                AgentEventType.INFO,
                {"message": "Assistant routed request to educator flow", "intent": intent},
            )
            return await generate_educator_lesson(
                user_question=message,
                thread_context="",
                llm_client=llm_client,
            )

        run_edu = await steady_ai_internal_runtime.run_agent(
            agent_id=route.tool_name,
            user_id=user_id,
            input_data={"message": message, "intent": intent, "conversationId": fallback_conv_id},
            execute=_run_educator,
            db=db,
        )
        lesson = run_edu.output
        lesson_text = str(lesson["lesson"])
        cards = build_cards(
            reply=lesson_text,
            reasoning=[{"title": "Route", "detail": "Routed to educator flow for evidence-oriented clarification."}],
            route=route,
            intent=intent,
        )
        response = AssistantMessageResponse(
            reply=lesson_text,
            conversation_id=fallback_conv_id,
            disclaimer=str(lesson["disclaimer"]),
            routed_to="EDUCATOR",
            intent=intent,
            tool_invocations=[route.tool_name],
            agent_run_id=run_edu.run_id,
            cards=cards,
        )
        return await _persist_or_warn(
            db,
            response=response,
            user_uuid=user_uuid,
            conversation_uuid=conversation_uuid,
            prompt=message,
        )

    if route.agent_type == "MEAL_PLANNER":
        if is_nutrition_log_request(message):
            if user_uuid is None:
                raise AppError(401, "Sign in is required to log nutrition.")

            async def _run_nutrition_log(ctx: AgentRuntimeExecutionContext) -> AssistantNutritionLog:
                await ctx.log_event(
                    AgentEventType.INFO,
                    {"message": "Assistant routed request to nutrition logging flow", "intent": intent},
                )
                meal_text = extract_meal_text(message) or message
                preset_items = known_meal_items(meal_text)
                entry = await ingest_nutrition_entry(
                    db,
                    user_id=user_uuid,
                    payload=IngestNutritionRequest(
                        input_type=NutritionInputType.TEXT.value,
                        raw_text=meal_text,
                        items=preset_items,
                    ),
                    settings=settings,
                    http_client=http_client,
                )
                today_summary = await _get_nutrition_summary_today(db, user_uuid)
                return AssistantNutritionLog(
                    entry_id=str(entry.id),
                    meal_text=meal_text,
                    consumed_at=entry.consumed_at,
                    totals=AssistantNutritionTotals(
                        calories=_js_round(float(entry.total_calories)),
                        protein_g=_num(float(entry.total_protein_g)),
                        carbs_g=_num(float(entry.total_carbs_g)),
                        fat_g=_num(float(entry.total_fat_g)),
                    ),
                    today_summary=today_summary,
                )

            run_log = await steady_ai_internal_runtime.run_agent(
                agent_id="steadyai.nutrition_coach",
                user_id=user_id,
                input_data={
                    "message": message,
                    "intent": intent,
                    "conversationId": fallback_conv_id,
                    "agentType": "NUTRITION_LOG",
                },
                execute=_run_nutrition_log,
                db=db,
            )
            nutrition_log = run_log.output
            reply_text = format_nutrition_log_reply(nutrition_log)
            cards = build_cards(
                reply=reply_text,
                reasoning=[
                    {"title": "Saved", "detail": "This was treated as a nutrition log request, not a recipe request."},
                    {"title": "Estimate", "detail": "Nutrition totals are estimates based on the meal description."},
                ],
                route=route,
                intent=intent,
            )
            response = AssistantMessageResponse(
                reply=reply_text,
                conversation_id=fallback_conv_id,
                disclaimer=NUTRITION_DISCLAIMER,
                routed_to="NUTRITION_LOG",
                intent=intent,
                tool_invocations=["steadyai.log_nutrition_intake"],
                agent_run_id=run_log.run_id,
                nutrition_log=nutrition_log,
                cards=cards,
            )
            return await _persist_or_warn(
                db,
                response=response,
                user_uuid=user_uuid,
                conversation_uuid=conversation_uuid,
                prompt=message,
            )

        async def _run_meal_plan(ctx: AgentRuntimeExecutionContext) -> AssistantMealPlan:
            await ctx.log_event(
                AgentEventType.INFO,
                {
                    "message": "Assistant routed request to meal planning flow",
                    "intent": intent,
                    "agentType": route.agent_type,
                },
            )
            return await build_meal_plan(db, prompt=message, user_id=user_uuid)

        run_meal = await steady_ai_internal_runtime.run_agent(
            agent_id=route.tool_name,
            user_id=user_id,
            input_data={
                "message": message,
                "intent": intent,
                "agentType": route.agent_type,
                "conversationId": fallback_conv_id,
            },
            execute=_run_meal_plan,
            db=db,
        )
        meal_plan = run_meal.output
        reply_text = format_meal_reply(meal_plan)
        cards = build_cards(
            reply=reply_text,
            reasoning=[
                {"title": "Route", "detail": "Routed to nutrition support because the prompt asked for a meal idea."},
                {"title": "Plan", "detail": f"Built {len(meal_plan.options)} practical meal options with calories and protein."},
                {"title": "Visuals", "detail": "Included meal cards with food images and prep details."},
            ],
            route=route,
            intent=intent,
        )
        response = AssistantMessageResponse(
            reply=reply_text,
            conversation_id=fallback_conv_id,
            disclaimer=STANDARD_DISCLAIMER,
            routed_to="MEAL_PLANNER",
            intent=intent,
            tool_invocations=[route.tool_name],
            agent_run_id=run_meal.run_id,
            meal_plan=meal_plan,
            cards=cards,
        )
        return await _persist_or_warn(
            db,
            response=response,
            user_uuid=user_uuid,
            conversation_uuid=conversation_uuid,
            prompt=message,
        )

    assert route.agent_type is not None
    selected_agent: AgentChatType = route.agent_type

    async def _run_agent(ctx: AgentRuntimeExecutionContext) -> dict[str, Any]:
        await ctx.log_event(
            AgentEventType.INFO,
            {
                "message": "Assistant routed request to internal agent flow",
                "intent": intent,
                "agentType": selected_agent,
            },
        )
        return await generate_agent_chat_reply(
            agent_type=selected_agent,
            prompt=message,
            llm_client=llm_client,
            context=assistant_context,
        )

    run_agent = await steady_ai_internal_runtime.run_agent(
        agent_id=route.tool_name,
        user_id=user_id,
        input_data={
            "message": message,
            "intent": intent,
            "agentType": selected_agent,
            "conversationId": fallback_conv_id,
        },
        execute=_run_agent,
        db=db,
    )
    agent_result = run_agent.output
    reply_text = str(agent_result["text"])
    raw_reasoning = agent_result.get("reasoning")
    reasoning_list: list[dict[str, str]] = (
        [
            {"title": str(item.get("title", "")), "detail": str(item.get("detail", ""))}
            for item in raw_reasoning
            if isinstance(item, dict)
        ]
        if isinstance(raw_reasoning, list)
        else []
    )
    cards = build_cards(
        reply=reply_text,
        reasoning=reasoning_list,
        route=route,
        intent=intent,
    )
    response = AssistantMessageResponse(
        reply=reply_text,
        conversation_id=fallback_conv_id,
        disclaimer=STANDARD_DISCLAIMER,
        routed_to=selected_agent,
        intent=intent,
        tool_invocations=[route.tool_name],
        agent_run_id=run_agent.run_id,
        cards=cards,
    )
    return await _persist_or_warn(
        db,
        response=response,
        user_uuid=user_uuid,
        conversation_uuid=conversation_uuid,
        prompt=message,
    )
