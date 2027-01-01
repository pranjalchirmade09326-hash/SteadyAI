from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exercise import ExerciseMedia

logger = logging.getLogger(__name__)

WEAK_EXERCISE_TOKENS = frozenset({"the", "and", "or", "with", "machine", "barbell", "dumbbell", "cable"})


@dataclass(frozen=True, slots=True)
class MediaCatalogRow:
    display_name: str
    normalized_name: str
    thumbnail_label: str | None = None
    video_id: str | None = None
    embed_url: str | None = None
    media_url: str | None = None
    media_type: str | None = None
    gif_url: str | None = None
    video_url: str | None = None
    demo_url: str | None = None


def _make_youtube_entry(
    display_name: str,
    normalized_name: str,
    video_id: str,
    thumbnail_label: str | None = None,
) -> MediaCatalogRow:
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    return MediaCatalogRow(
        display_name=display_name,
        normalized_name=normalized_name,
        thumbnail_label=thumbnail_label or display_name,
        video_id=video_id,
        embed_url=f"https://www.youtube-nocookie.com/embed/{video_id}?rel=0",
        media_url=f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
        media_type="YOUTUBE",
        video_url=watch_url,
        demo_url=watch_url,
    )


STATIC_EXERCISE_CATALOG: tuple[MediaCatalogRow, ...] = (
    _make_youtube_entry("Jumping Jacks", "jumping jacks", "iSSAk4XCsRA"),
    _make_youtube_entry("Push-Up", "push-up", "IODxDxX7oi4"),
    _make_youtube_entry("Push-Up + Shoulder Tap", "push-up shoulder tap", "1kE1Kx5zJ6o"),
    _make_youtube_entry("Bodyweight Squat", "bodyweight squat", "aclHkVaku9U"),
    _make_youtube_entry("Bodyweight Box Squat", "bodyweight box squat", "u5n_aE2GgX4", "Box Squat"),
    _make_youtube_entry("March in Place", "march in place", "4m24k8o2d4k"),
    _make_youtube_entry("Glute Bridge", "glute bridge", "8BBbpHrPqQA"),
    _make_youtube_entry("Reverse Lunge", "reverse lunge", "QOVaHwm-Q6U"),
    _make_youtube_entry("Forearm Plank", "forearm plank", "pSHjTRCQxIw"),
    _make_youtube_entry("Mountain Climbers", "mountain climbers", "nmwgirgXLYM"),
    _make_youtube_entry("Bench Press", "bench press", "rT7DgCr-3pg"),
    _make_youtube_entry("Dumbbell Row", "dumbbell row", "roCP6wCXPqo"),
    _make_youtube_entry("Bicep Curl", "bicep curl", "ykJmrZ5v0Oo"),
    _make_youtube_entry("Overhead Press", "overhead press", "qEwKCR5JCog"),
    _make_youtube_entry("Romanian Deadlift", "romanian deadlift", "JCXUYuzwNrM"),
    _make_youtube_entry("Standing Calf Raise", "standing calf raise", "gwLzBJYoWlI", "Calf Raise"),
    _make_youtube_entry("Burpees", "burpees", "auBLPXO8Fww"),
    _make_youtube_entry("Squat Jumps", "squat jumps", "72BSZupb-1I"),
    _make_youtube_entry("High Knees", "high knees", "8opcQdC-V-U"),
    _make_youtube_entry("Cat-Cow Stretch", "cat-cow stretch", "w_UK8OV2L8A"),
    _make_youtube_entry("Downward Dog", "downward dog", "YQOpeWn_uHQ"),
    _make_youtube_entry("Dead Bug", "dead bug", "g_BYB0R-4Ws"),
    _make_youtube_entry("Bicycle Crunch", "bicycle crunch", "9FGilxCbdz8"),
)


def normalize_exercise_name(name: str) -> str:
    """Normalize exercise names for catalog lookup matching Node normalizeExerciseName."""
    step = name.lower()
    step = re.sub(r"^finisher:\s*", "", step, flags=re.IGNORECASE)
    step = step.replace("+", " ")
    step = re.sub(r"[^\w\s-]", "", step)
    step = re.sub(r"\s+", " ", step).strip()
    return step


def tokenize_exercise_name(name: str) -> set[str]:
    """Tokenize a normalized exercise name, dropping weak or short tokens."""
    return {
        tok.strip()
        for tok in normalize_exercise_name(name).split()
        if len(tok.strip()) > 2 and tok.strip() not in WEAK_EXERCISE_TOKENS
    }


def find_best_exercise_media_match(exercise_name: str, rows: list[MediaCatalogRow]) -> str | None:
    """Find best catalog normalized_name via exact match or >=2-token >=0.5 score overlap."""
    normalized = normalize_exercise_name(exercise_name)
    for row in rows:
        if row.normalized_name == normalized:
            return row.normalized_name

    tokens = tokenize_exercise_name(exercise_name)
    if not tokens:
        return None

    best_name: str | None = None
    best_score = 0.0
    for row in rows:
        row_tokens = tokenize_exercise_name(row.normalized_name)
        overlap = len(tokens & row_tokens)
        score = overlap / max(len(tokens), len(row_tokens), 1)
        if overlap >= 2 and score >= 0.5 and (best_name is None or score > best_score):
            best_name = row.normalized_name
            best_score = score

    return best_name


async def attach_exercise_media(
    exercises: list[dict[str, Any]],
    *,
    session: AsyncSession | None = None,
) -> list[dict[str, Any]]:
    """Enrich exercise dicts with ExerciseMedia DB rows and static YouTube fallback catalog."""
    normalized_names = {
        norm
        for ex in exercises
        if (norm := normalize_exercise_name(str(ex.get("name") or "")))
    }
    if not normalized_names:
        return exercises

    db_rows: list[MediaCatalogRow] = []
    if session is not None:
        try:
            orm_rows = list((await session.scalars(select(ExerciseMedia))).all())
            db_rows = [
                MediaCatalogRow(
                    display_name=row.display_name,
                    normalized_name=row.normalized_name,
                    thumbnail_label=row.thumbnail_label,
                    media_url=row.media_url,
                    media_type=row.media_type.value,
                    gif_url=row.gif_url,
                    video_url=row.video_url,
                    demo_url=row.demo_url,
                )
                for row in orm_rows
            ]
        except SQLAlchemyError as exc:
            logger.warning("Failed to query ExerciseMedia table; using static catalog fallback: %s", exc)
            db_rows = []

    rows = [*db_rows, *STATIC_EXERCISE_CATALOG]
    by_name: dict[str, MediaCatalogRow] = {}
    for row in rows:
        by_name.setdefault(row.normalized_name, row)

    enriched: list[dict[str, Any]] = []
    for exercise in exercises:
        name = str(exercise.get("name") or "")
        match_key = find_best_exercise_media_match(name, rows)
        match = by_name.get(match_key) if match_key else None
        # Match JS encodeURIComponent unescaped character set (-_.!~*'()).
        search_q = quote(f"{name} exercise proper form video tutorial", safe="-_.!~*'()")
        default_youtube_url = f"https://www.youtube.com/results?search_query={search_q}"

        if match is None:
            enriched.append(
                {
                    **exercise,
                    "thumbnailLabel": exercise.get("thumbnailLabel") or name,
                    "demoUrl": exercise.get("demoUrl") or default_youtube_url,
                    "videoUrl": exercise.get("videoUrl") or default_youtube_url,
                    "mediaType": exercise.get("mediaType") or "MP4",
                }
            )
            continue

        media_url = match.media_url or match.video_url or match.gif_url or exercise.get("mediaUrl")
        embed_url = match.embed_url or (
            f"https://www.youtube-nocookie.com/embed/{match.video_id}?rel=0" if match.video_id else None
        )
        resolved_type = (
            match.media_type
            if match.media_type and match.media_type != "NONE"
            else ("MP4" if match.video_url else ("GIF" if match.gif_url else (exercise.get("mediaType") or "MP4")))
        )

        enriched.append(
            {
                **exercise,
                "thumbnailLabel": (
                    match.thumbnail_label
                    or match.display_name
                    or exercise.get("thumbnailLabel")
                    or name
                ),
                "mediaUrl": media_url,
                "mediaType": resolved_type or "YOUTUBE",
                "gifUrl": match.gif_url if match.gif_url is not None else exercise.get("gifUrl"),
                "videoUrl": match.video_url or exercise.get("videoUrl") or match.demo_url or default_youtube_url,
                "demoUrl": match.demo_url or exercise.get("demoUrl") or default_youtube_url,
                "embedUrl": embed_url,
                "videoId": match.video_id,
            }
        )

    return enriched
