from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings, get_http_client
from app.core.errors import AppError
from app.core.rate_limit import limiter
from app.schemas.educator import (
    EducatorLessonResponse,
    EducatorMythCorrectionResponse,
    EducatorRequest,
)
from app.services.educator import generate_educator_lesson, generate_myth_correction
from app.services.llm import FakeLlmAdapter, create_llm_client_for_user

router = APIRouter(tags=["educator"])


@router.post(
    "/educator",
    response_model=EducatorLessonResponse | EducatorMythCorrectionResponse,
    response_model_by_alias=True,
)
@limiter.limit("20/minute")
async def educator_route(
    request: Request,
    payload: EducatorRequest,
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EducatorLessonResponse | EducatorMythCorrectionResponse:
    """Generate an educational lesson or non-confrontational myth correction."""
    community_post_text = payload.community_post_text
    user_question = payload.user_question
    thread_context = payload.thread_context

    if not community_post_text and not user_question:
        raise AppError(400, "Either userQuestion or communityPostText is required")

    if "community_post_text" in payload.model_fields_set and (
        not isinstance(community_post_text, str) or not community_post_text.strip()
    ):
        raise AppError(400, "communityPostText must be a non-empty string when provided")

    if "user_question" in payload.model_fields_set and (
        not isinstance(user_question, str) or not user_question.strip()
    ):
        raise AppError(400, "userQuestion must be a non-empty string when provided")

    if "thread_context" in payload.model_fields_set and not isinstance(thread_context, str):
        raise AppError(400, "threadContext must be a string when provided")

    settings = get_app_settings(request)
    fake_obj = getattr(getattr(request.app, "state", None), "fake_llm", None)
    fake_adapter = fake_obj if isinstance(fake_obj, FakeLlmAdapter) else None
    llm_client = await create_llm_client_for_user(
        db,
        user_id=current_user.user_id,
        settings=settings,
        http_client=get_http_client(request),
        fake_adapter=fake_adapter,
    )

    if isinstance(community_post_text, str) and community_post_text:
        myth = await generate_myth_correction(
            community_post_text=community_post_text,
            thread_context=thread_context if isinstance(thread_context, str) else None,
            llm_client=llm_client,
        )
        return EducatorMythCorrectionResponse.model_validate({"mode": "myth-correction", **myth})

    lesson = await generate_educator_lesson(
        user_question=str(user_question),
        thread_context=thread_context if isinstance(thread_context, str) else None,
        llm_client=llm_client,
    )
    return EducatorLessonResponse.model_validate({"mode": "lesson", **lesson})
