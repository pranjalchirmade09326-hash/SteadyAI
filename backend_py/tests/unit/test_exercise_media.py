from __future__ import annotations

import pytest

from app.services.exercise_media import (
    STATIC_EXERCISE_CATALOG,
    attach_exercise_media,
    find_best_exercise_media_match,
    normalize_exercise_name,
    tokenize_exercise_name,
)


def test_normalize_and_tokenize_exercise_name() -> None:
    assert normalize_exercise_name("Finisher: Push-Up + Shoulder Tap!") == "push-up shoulder tap"
    assert normalize_exercise_name("Dumbbell   Bicep  Curl (Slow)") == "dumbbell bicep curl slow"

    tokens = tokenize_exercise_name("Dumbbell Romanian Deadlift with Machine")
    assert "dumbbell" not in tokens
    assert "with" not in tokens
    assert "machine" not in tokens
    assert tokens == {"romanian", "deadlift"}


def test_fuzzy_matching_threshold_and_weak_tokens() -> None:
    rows = list(STATIC_EXERCISE_CATALOG)
    assert find_best_exercise_media_match("Finisher: Push-Up", rows) == "push-up"
    assert find_best_exercise_media_match("Bodyweight Box Squat Tempo", rows) == "bodyweight box squat"
    assert find_best_exercise_media_match("Dumbbell Bicep Curl", rows) == "bicep curl"
    # Single strong token with low ratio should not mismatch
    assert find_best_exercise_media_match("Kettlebell Goblet Swing Complex", rows) is None


@pytest.mark.asyncio
async def test_attach_exercise_media_catalog_and_youtube_search_fallback() -> None:
    enriched = await attach_exercise_media(
        [
            {"name": "Finisher: Glute Bridge", "sets": 3},
            {"name": "Custom Isometric Hold", "sets": 2},
        ]
    )
    assert len(enriched) == 2

    bridge = enriched[0]
    assert bridge["mediaType"] == "YOUTUBE"
    assert bridge["videoId"] == "8BBbpHrPqQA"
    assert bridge["embedUrl"] == "https://www.youtube-nocookie.com/embed/8BBbpHrPqQA?rel=0"
    assert bridge["mediaUrl"] == "https://img.youtube.com/vi/8BBbpHrPqQA/hqdefault.jpg"

    custom = enriched[1]
    assert custom["mediaType"] == "MP4"
    assert custom["thumbnailLabel"] == "Custom Isometric Hold"
    assert "youtube.com/results?search_query=" in custom["demoUrl"]
