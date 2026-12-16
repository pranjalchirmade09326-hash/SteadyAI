from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings, optional_auth
from app.core.errors import AppError
from app.schemas.onboarding import OnboardingRequest, OnboardingResponse
from app.services.onboarding import complete_onboarding

router = APIRouter(tags=["onboarding"])


@router.post(
    "/onboarding",
    status_code=200,
    response_model=OnboardingResponse,
    response_model_by_alias=True,
)
async def submit_onboarding(
    request: Request,
    payload: OnboardingRequest,
    current_user: Annotated[CurrentUser | None, Depends(optional_auth)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> OnboardingResponse:
    """Complete user onboarding, assigning matched group and 30-day challenge."""
    if current_user is None:
        if not settings.allow_anon_onboarding:
            await authenticate(request)
            raise AppError(401, "Missing Bearer token")
        final_user_id = str(uuid.uuid4())
        user_email: str | None = None
    else:
        final_user_id = current_user.user_id
        user_email = current_user.email

    if (
        not isinstance(payload.primary_goal, str)
        or not payload.primary_goal.strip()
        or not isinstance(payload.experience_level, str)
        or not payload.experience_level.strip()
        or not isinstance(payload.time_availability, str)
        or not payload.time_availability.strip()
        or not isinstance(payload.dietary_preferences, list)
        or not all(isinstance(item, str) for item in payload.dietary_preferences)
    ):
        raise AppError(
            400,
            "primaryGoal, experienceLevel, dietaryPreferences[], and timeAvailability are required",
        )

    return await complete_onboarding(
        db,
        user_id=final_user_id,
        email=user_email,
        primary_goal=payload.primary_goal,
        experience_level=payload.experience_level,
        dietary_preferences=payload.dietary_preferences,
        time_availability=payload.time_availability,
    )
