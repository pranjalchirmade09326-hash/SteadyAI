from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings
from app.core.errors import parse_json_body_strict
from app.schemas.store import (
    CreateStoreCoachFeedbackRequest,
    CreateStoreCoachFeedbackResponse,
    MyCoachFeedbackListResponse,
    StoreCartItemResponse,
    StoreCartResponse,
    StoreCheckoutResponse,
    StoreMessageResponse,
    StoreOrdersListResponse,
    StoreProductDetailSchema,
    StoreProductsResponse,
    StoreRecommendationRequest,
    StoreRecommendationsResponse,
    StoreWishlistResponse,
    StoreWishlistUpsertResponse,
)
from app.services.store import (
    add_to_store_cart,
    add_to_store_wishlist,
    checkout_store_cart,
    create_store_coach_feedback,
    delete_store_cart_item,
    delete_store_wishlist_item,
    get_my_coach_feedback_requests,
    get_my_store_orders,
    get_store_cart,
    get_store_product_detail,
    get_store_products,
    get_store_wishlist,
    recommend_store_products,
    update_store_cart_item,
)

router = APIRouter(prefix="/store", tags=["store"])


@router.get("/products", response_model=StoreProductsResponse, response_model_by_alias=True)
async def store_products_route(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoreProductsResponse:
    return await get_store_products(session)


@router.get(
    "/products/{product_id}",
    response_model=StoreProductDetailSchema,
    response_model_by_alias=True,
)
async def store_product_detail_route(
    product_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> StoreProductDetailSchema:
    return await get_store_product_detail(session, product_id)


@router.get("/cart", response_model=StoreCartResponse, response_model_by_alias=True)
async def store_get_cart_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreCartResponse:
    return await get_store_cart(session, user_id=uuid.UUID(current_user.user_id))


@router.post("/cart", response_model=StoreCartItemResponse, response_model_by_alias=True)
async def store_add_cart_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreCartItemResponse:
    raw_body = await parse_json_body_strict(request)
    return await add_to_store_cart(session, user_id=uuid.UUID(current_user.user_id), raw_body=raw_body)


@router.patch("/cart/{product_id}", response_model=StoreMessageResponse, response_model_by_alias=True)
async def store_update_cart_route(
    product_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreMessageResponse:
    raw_body = await parse_json_body_strict(request)
    return await update_store_cart_item(
        session,
        user_id=uuid.UUID(current_user.user_id),
        product_id_raw=product_id,
        raw_body=raw_body,
    )


@router.delete("/cart/{product_id}", status_code=204)
async def store_delete_cart_route(
    product_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> Response:
    await delete_store_cart_item(
        session,
        user_id=uuid.UUID(current_user.user_id),
        product_id_raw=product_id,
    )
    return Response(status_code=204)


@router.get("/wishlist", response_model=StoreWishlistResponse, response_model_by_alias=True)
async def store_get_wishlist_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreWishlistResponse:
    return await get_store_wishlist(session, user_id=uuid.UUID(current_user.user_id))


@router.post("/wishlist", response_model=StoreWishlistUpsertResponse, response_model_by_alias=True)
async def store_add_wishlist_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreWishlistUpsertResponse:
    raw_body = await parse_json_body_strict(request)
    return await add_to_store_wishlist(
        session,
        user_id=uuid.UUID(current_user.user_id),
        raw_body=raw_body,
    )


@router.delete("/wishlist/{product_id}", status_code=204)
async def store_delete_wishlist_route(
    product_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> Response:
    await delete_store_wishlist_item(
        session,
        user_id=uuid.UUID(current_user.user_id),
        product_id_raw=product_id,
    )
    return Response(status_code=204)


@router.get("/orders/my", response_model=StoreOrdersListResponse, response_model_by_alias=True)
async def store_orders_my_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreOrdersListResponse:
    return await get_my_store_orders(session, user_id=uuid.UUID(current_user.user_id))


@router.post(
    "/checkout",
    response_model=StoreCheckoutResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
)
async def store_checkout_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> StoreCheckoutResponse:
    raw_body = await parse_json_body_strict(request)
    return await checkout_store_cart(
        session,
        user_id=uuid.UUID(current_user.user_id),
        raw_body=raw_body,
    )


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
