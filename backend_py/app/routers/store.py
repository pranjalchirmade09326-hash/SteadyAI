from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings
from app.schemas.store import (
    CreateStoreCoachFeedbackRequest,
    CreateStoreCoachFeedbackResponse,
    MyCoachFeedbackListResponse,
    StoreProductsResponse,
    StoreRecommendationRequest,
    StoreRecommendationsResponse,
)
from app.services.store import (
    create_store_coach_feedback,
    get_my_coach_feedback_requests,
    get_store_products,
    recommend_store_products,
)

router = APIRouter(prefix="/store", tags=["store"])


@router.get("/products", response_model=StoreProductsResponse, response_model_by_alias=True)
async def store_products_route(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoreProductsResponse:
    return await get_store_products(session)


@router.post("/recommendations", response_model=StoreRecommendationsResponse, response_model_by_alias=True)
async def store_recommendations_route(
    payload: StoreRecommendationRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreRecommendationsResponse:
    return await recommend_store_products(
        session,
        user_id=payload.user_id,
        profile=payload.profile,
    )


@router.get("/coach-feedback/my", response_model=MyCoachFeedbackListResponse, response_model_by_alias=True)
async def store_my_coach_feedback_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> MyCoachFeedbackListResponse:
    return await get_my_coach_feedback_requests(session, user_id=uuid.UUID(current_user.user_id))


@router.post(
    "/coach-feedback",
    response_model=CreateStoreCoachFeedbackResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
)
async def store_create_coach_feedback_route(
    payload: CreateStoreCoachFeedbackRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> CreateStoreCoachFeedbackResponse:
    return await create_store_coach_feedback(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=payload,
        settings=settings,
    )
