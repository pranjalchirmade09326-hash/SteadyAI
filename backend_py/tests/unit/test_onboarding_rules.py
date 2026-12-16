from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.services.onboarding import has_limited_time, resolve_group_rule, start_of_utc_day


@pytest.mark.parametrize(
    ("primary_goal", "experience_level", "dietary_preferences", "time_availability", "expected_group"),
    [
        ("Build strength and muscle", "advanced", [], "60 minutes", "Strength Builders"),
        ("Athletic performance", "beginner", ["vegan"], "15 min", "Strength Builders"),
        ("Weight management", "intermediate", [], "45 minutes", "Fat Loss Circle"),
        ("Lose fat steadily", "beginner", ["vegetarian"], "15 min", "Fat Loss Circle"),
        ("General health", "intermediate", ["plant-based"], "45 minutes", "Plant Powered Crew"),
        ("Better energy", "beginner", ["strict vegan"], "20 min", "Plant Powered Crew"),
        ("Daily movement", "new to fitness", ["omnivore"], "45 minutes", "Foundations Crew"),
        ("Cardio endurance", "Beginner", [], "15 min", "Foundations Crew"),
        ("Flexibility", "intermediate", [], "busy schedule", "Busy Momentum"),
        ("Consistency", "intermediate", [], "short 20 min", "Busy Momentum"),
        ("Consistency", "intermediate", [], "30 minutes max", "Busy Momentum"),
        ("Mobility", "intermediate", [], "45 minutes", "Consistency Club"),
    ],
)
def test_onboarding_keyword_priority_rules(
    primary_goal: str,
    experience_level: str,
    dietary_preferences: list[str],
    time_availability: str,
    expected_group: str,
) -> None:
    rule = resolve_group_rule(
        primary_goal=primary_goal,
        experience_level=experience_level,
        dietary_preferences=dietary_preferences,
        time_availability=time_availability,
    )
    assert rule.name == expected_group


def test_has_limited_time_boundaries() -> None:
    assert has_limited_time("30") is True
    assert has_limited_time("30 minutes/day") is True
    assert has_limited_time("31 minutes/day") is False
    assert has_limited_time("Very busy") is True
    assert has_limited_time("short window") is True
    assert has_limited_time("limited hours") is True
    assert has_limited_time("evenings") is False


def test_start_of_utc_day() -> None:
    dt = datetime(2026, 12, 8, 17, 45, 12, 500000, tzinfo=UTC)
    assert start_of_utc_day(dt) == datetime(2026, 12, 8, 0, 0, 0, tzinfo=UTC)
