from __future__ import annotations

from typing import Any

from app.schemas.common import CamelModel


class AgentChatRequest(CamelModel):
    """Request payload for POST /api/agents/respond."""

    agent_type: Any = None
    prompt: Any = None


class AgentReasoningItem(CamelModel):
    """Structured reasoning card returned alongside agent chat replies."""

    title: str
    detail: str


class AgentChatResponse(CamelModel):
    """Response payload for POST /api/agents/respond."""

    text: str
    reasoning: list[AgentReasoningItem]
