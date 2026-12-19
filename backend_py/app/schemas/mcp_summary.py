from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict

from app.schemas.common import CamelModel


class McpUserSummaryRequest(CamelModel):
    """Request payload for POST /api/mcp/user-summary."""

    model_config = ConfigDict(extra="allow")

    profile: Any = None
    challenge_activity: Any = None
    community_engagement: Any = None
    purchase_history: Any = None


class McpSummaryProfile(CamelModel):
    onboarding_completed: bool
    primary_goal: str | None
    experience_level: str | None
    dietary_preferences: list[str]
    time_availability: str | None


class McpSummaryCheckIns(CamelModel):
    total: int
    completed: int
    partial: int
    skipped: int
    completion_rate: float
    last_check_in_at: str | None


class McpSummaryChallengeActivity(CamelModel):
    active_challenge_id: str | None
    participation_status: str | None
    check_ins: McpSummaryCheckIns


class McpSummaryCommunityEngagement(CamelModel):
    posts_count: int
    reactions_given_count: int
    reactions_received_count: int
    last_post_at: str | None


class McpSummaryPurchaseHistory(CamelModel):
    total_purchases: int
    total_spent_cents: int
    average_order_value_cents: int
    last_purchase_at: str | None
    top_product_ids: list[str]


class McpSummarySafety(CamelModel):
    pii_included: Literal[False] = False
    raw_health_data_included: Literal[False] = False


class McpUserSummaryResponse(CamelModel):
    """Response payload for POST /api/mcp/user-summary."""

    schema_version: Literal["v1"] = "v1"
    generated_at: str
    user_id: str
    profile: McpSummaryProfile
    challenge_activity: McpSummaryChallengeActivity
    community_engagement: McpSummaryCommunityEngagement
    purchase_history: McpSummaryPurchaseHistory
    safety: McpSummarySafety
