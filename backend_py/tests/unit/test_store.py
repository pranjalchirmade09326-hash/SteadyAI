from __future__ import annotations

from app.schemas.store import StoreProductSchema
from app.services.store import (
    DUMMY_STORE_PRODUCTS,
    build_who_its_for,
    build_who_its_not_for,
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


def test_dummy_store_products_fallback_has_three_items() -> None:
    assert len(DUMMY_STORE_PRODUCTS) == 3
    assert all(p.currency == "USD" for p in DUMMY_STORE_PRODUCTS)
