from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings, get_http_client, optional_auth
from app.core.errors import parse_json_body_strict
from app.core.rate_limit import limiter
from app.schemas.assistant import (
    AssistantConversationsResponse,
    AssistantHistoryResponse,
    AssistantMessageResponse,
)
from app.services.assistant import (
    get_assistant_history,
    handle_assistant_message,
    list_assistant_conversations,
)
from app.services.llm import FakeLlmAdapter, create_llm_client_for_user

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get(
    "/history",
    response_model=AssistantHistoryResponse,
    response_model_by_alias=True,
)
async def get_assistant_history_route(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
    conversation_id: Annotated[str | None, Query(alias="conversationId")] = None,
) -> AssistantHistoryResponse:
    """Return latest or requested own assistant conversation with last 30 messages."""
    return await get_assistant_history(db, user_id=current_user.user_id, conversation_id=conversation_id)


@router.get(
    "/conversations",
    response_model=AssistantConversationsResponse,
    response_model_by_alias=True,
)
async def list_assistant_conversations_route(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AssistantConversationsResponse:
    """List up to 5 recent assistant conversations for the authenticated user."""
    return await list_assistant_conversations(db, user_id=current_user.user_id)


@router.post(
    "/message",
    response_model=AssistantMessageResponse,
    response_model_by_alias=True,
)
@limiter.limit("20/minute")
async def post_assistant_message_route(
    request: Request,
    current_user: Annotated[CurrentUser | None, Depends(optional_auth)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    """Process an assistant message (optional auth; guest nutrition logging returns 401)."""
    raw_body = await parse_json_body_strict(request)
    settings = get_app_settings(request)
    http_client = get_http_client(request)
    fake_obj = getattr(getattr(request.app, "state", None), "fake_llm", None)
    fake_adapter = fake_obj if isinstance(fake_obj, FakeLlmAdapter) else None
    llm_client = await create_llm_client_for_user(
        db,
        user_id=current_user.user_id if current_user is not None else None,
        settings=settings,
        http_client=http_client,
        fake_adapter=fake_adapter,
    )
    result = await handle_assistant_message(
        db,
        raw_body=raw_body,
        user_id=current_user.user_id if current_user is not None else None,
        llm_client=llm_client,
        settings=settings,
        http_client=http_client,
    )
    payload = result.model_dump(mode="json", by_alias=True, exclude_none=True)
    # Match Node JSON shape: agentRunId is always emitted (null for guest/clinical responses).
    payload["agentRunId"] = result.agent_run_id
    return JSONResponse(status_code=200, content=payload)
