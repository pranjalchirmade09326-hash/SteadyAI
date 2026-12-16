from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.workouts import TodayWorkoutItemSchema, WorkoutSessionSummaryRequest


@pytest.mark.parametrize(
    ("raw_rpe", "expected_type", "expected_val"),
    [
        ("Too Easy", str, "Too Easy"),
        ("Just Right", str, "Just Right"),
        ("Too Hard", str, "Too Hard"),
        ("7", str, "7"),
        (7, int, 7),
        (7.5, float, 7.5),
        (None, type(None), None),
    ],
)
def test_workout_rpe_rating_preserves_exact_type(
    raw_rpe: float | str | None,
    expected_type: type[object],
    expected_val: float | str | None,
) -> None:
    req = WorkoutSessionSummaryRequest(
        totalDurationMinutes=25,
        rpeRating=raw_rpe,
        feedback="Custom Feedback Text",
    )
    assert type(req.rpe_rating) is expected_type
    assert req.rpe_rating == expected_val
    assert req.feedback == "Custom Feedback Text"

    item = TodayWorkoutItemSchema(
        id=uuid.uuid4(),
        session_id="s-1",
        title="Push Day",
        duration_minutes=25,
        completed_exercises=4,
        total_exercises=4,
        feedback=req.feedback,
        rpe_rating=req.rpe_rating,
        started_at=datetime.now(UTC),
    )
    dumped = item.model_dump(by_alias=True, mode="json")
    assert dumped["rpeRating"] == expected_val
    assert type(dumped["rpeRating"]) is expected_type


def test_workout_rpe_rating_omitted_and_rejects_bool() -> None:
    req = WorkoutSessionSummaryRequest(totalDurationMinutes=15)
    assert req.rpe_rating is None
    with pytest.raises(ValidationError):
        WorkoutSessionSummaryRequest(totalDurationMinutes=15, rpeRating=True)  # type: ignore[arg-type]
