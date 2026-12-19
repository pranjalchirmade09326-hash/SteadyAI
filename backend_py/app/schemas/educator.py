from __future__ import annotations

from typing import Any, Literal

from app.schemas.common import CamelModel


class EducatorRequest(CamelModel):
    """Request payload for POST /api/educator."""

    user_question: Any = None
    thread_context: Any = None
    community_post_text: Any = None


class MythCitationSchema(CamelModel):
    """Verified HTTP(S) citation item for educator myth corrections."""

    title: str
    url: str


class EducatorLessonResponse(CamelModel):
    """Response payload for POST /api/educator lesson mode."""

    mode: Literal["lesson"] = "lesson"
    lesson: str
    word_count: int
    disclaimer: str
    evidence_basis: list[str]
    provider: Literal["llm", "fallback"]


class EducatorMythCorrectionResponse(CamelModel):
    """Response payload for POST /api/educator myth-correction mode."""

    mode: Literal["myth-correction"] = "myth-correction"
    suggested_correction: str
    context: str
    citations: list[MythCitationSchema]
    disclaimer: str
    provider: Literal["llm", "fallback"]
