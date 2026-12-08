from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.schemas.community import (
    CommunityDailySummaryResponse,
    CommunityFeedResponse,
    CreatePostRequest,
    CreateReactionRequest,
    DailySummaryRequest,
    PostResponse,
)
from app.services.community import (
    create_community_post,
    delete_community_reaction,
    generate_community_daily_summary,
    get_community_feed,
    upsert_community_reaction,
)

router = APIRouter(prefix="/community", tags=["community"])


@router.get("/feed", response_model=CommunityFeedResponse, response_model_by_alias=True)
async def get_feed_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    limit: int | None = None,
    cursor_created_at: Annotated[str | None, Query(alias="cursorCreatedAt")] = None,
    cursor_id: Annotated[str | None, Query(alias="cursorId")] = None,
) -> CommunityFeedResponse:
    return await get_community_feed(
        session,
        uuid.UUID(current_user.user_id),
        limit=limit,
        cursor_created_at=cursor_created_at,
        cursor_id=cursor_id,
    )


@router.post("/posts", status_code=201, response_model=PostResponse, response_model_by_alias=True)
async def create_post_route(
    body: CreatePostRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> PostResponse:
    return await create_community_post(
        session,
        uuid.UUID(current_user.user_id),
        raw_type=body.type,
        raw_content=body.content,
    )


@router.post(
    "/posts/{post_id}/reactions",
    response_model=PostResponse,
    response_model_by_alias=True,
)
async def upsert_reaction_route(
    post_id: str,
    body: CreateReactionRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> PostResponse:
    return await upsert_community_reaction(
        session,
        uuid.UUID(current_user.user_id),
        post_id=post_id,
        raw_type=body.type,
    )


@router.delete("/posts/{post_id}/reactions", status_code=204)
async def delete_reaction_route(
    post_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> Response:
    await delete_community_reaction(
        session,
        uuid.UUID(current_user.user_id),
        post_id=post_id,
    )
    return Response(status_code=204)


@router.post(
    "/daily-summary",
    response_model=CommunityDailySummaryResponse,
    response_model_by_alias=True,
)
async def daily_summary_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    body: DailySummaryRequest | None = None,
) -> CommunityDailySummaryResponse:
    since_hours = body.since_hours if body is not None else None
    return await generate_community_daily_summary(
        session,
        uuid.UUID(current_user.user_id),
        since_hours=since_hours,
    )
