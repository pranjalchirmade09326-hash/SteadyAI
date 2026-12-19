from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings, get_http_client
from app.core.errors import AppError
from app.core.rate_limit import limiter
from app.schemas.agents import AgentChatRequest, AgentChatResponse
from app.services.agent_chat import ALLOWED_AGENT_TYPES, generate_agent_chat_reply
from app.services.llm import FakeLlmAdapter, create_llm_client_for_user

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post(
    "/respond",
    response_model=AgentChatResponse,
    response_model_by_alias=True,
)
@limiter.limit("20/minute")
async def respond_agent_route(
    request: Request,
    payload: AgentChatRequest,
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AgentChatResponse:
    """Dispatch an authenticated agent chat prompt (MEAL_PLANNER, HABIT_COACH, COMMUNITY_GUIDE)."""
    agent_type = payload.agent_type
    if not isinstance(agent_type, str) or not agent_type or agent_type not in ALLOWED_AGENT_TYPES:
        raise AppError(400, "agentType must be one of MEAL_PLANNER, HABIT_COACH, COMMUNITY_GUIDE")

    if not isinstance(payload.prompt, str) or not payload.prompt.strip():
        raise AppError(400, "prompt is required")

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
    result = await generate_agent_chat_reply(
        agent_type=agent_type,
        prompt=payload.prompt,
        llm_client=llm_client,
    )
    return AgentChatResponse.model_validate(result)
