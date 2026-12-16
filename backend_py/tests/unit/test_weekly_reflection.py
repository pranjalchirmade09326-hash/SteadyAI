from __future__ import annotations

from app.schemas.challenges import WeeklyReflectionRequest
from app.services.challenges import generate_weekly_reflection


def test_weekly_reflection_high_consistency() -> None:
    res = generate_weekly_reflection(
        WeeklyReflectionRequest(
            challengeId="50000000-0000-4000-8000-000000000001",
            weekLabel="Week 1",
            totalCheckIns=5,
            completedCount=4,
            partialCount=1,
            skippedCount=0,
        )
    )
    assert res.challenge_id == "50000000-0000-4000-8000-000000000001"
    assert res.week_label == "Week 1"
    assert res.metrics.total_check_ins == 5
    assert res.metrics.completion_rate == 100
    assert res.insights == [
        "You showed strong consistency this week with a 100% completion rate.",
        "You logged 4 fully completed days, which is meaningful progress.",
        "1 partial check-in show that you stayed engaged even on busy days.",
    ]


def test_weekly_reflection_mid_and_low_bands_and_singular_plural() -> None:
    mid = generate_weekly_reflection(
        WeeklyReflectionRequest(
            weekLabel="   ",
            totalCheckIns=4,
            completedCount=1,
            partialCount=1,
            skippedCount=2,
        )
    )
    assert mid.challenge_id is None
    assert mid.week_label == "Current Week"
    assert mid.metrics.completion_rate == 50
    assert mid.insights[1] == "You logged 1 fully completed day, which is meaningful progress."

    low = generate_weekly_reflection(
        WeeklyReflectionRequest(
            totalCheckIns=2,
            completedCount=0,
            partialCount=0,
            skippedCount=3,
        )
    )
    assert low.metrics.total_check_ins == 3
    assert low.metrics.completion_rate == 0
    assert "3 skipped days" in low.insights[2]
    assert "lighter target next week" in low.suggestion


def test_weekly_reflection_clamps_negative_floats() -> None:
    res = generate_weekly_reflection(
        WeeklyReflectionRequest(
            totalCheckIns=-4,
            completedCount=2.9,
            partialCount=0,
            skippedCount=2.1,
        )
    )
    assert res.metrics.total_check_ins == 4
    assert res.metrics.completed_count == 2
    assert res.metrics.skipped_count == 2
    assert res.metrics.completion_rate == 50
