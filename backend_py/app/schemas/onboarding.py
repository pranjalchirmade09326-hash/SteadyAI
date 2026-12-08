from __future__ import annotations

from typing import Any

from app.models.enums import ChallengeStatus, ParticipationStatus
from app.schemas.common import CamelModel, JsDatetime


class OnboardingRequest(CamelModel):
    """Onboarding payload mirrored from src/routes/onboarding.ts."""

    primary_goal: Any = None
    experience_level: Any = None
    dietary_preferences: Any = None
    time_availability: Any = None


class OnboardingGroupSummary(CamelModel):
    """Matched community group summary."""

    id: str
    name: str
    description: str | None = None


class OnboardingChallengeSummary(CamelModel):
    """Assigned active 30-day challenge summary."""

    id: str
    title: str
    description: str | None = None
    daily_task_description: str | None = None
    starts_at: JsDatetime | None = None
    ends_at: JsDatetime | None = None
    status: ChallengeStatus
    group: OnboardingGroupSummary


class OnboardingParticipationSummary(CamelModel):
    """User's challenge participation record."""

    id: str
    status: ParticipationStatus
    created_at: JsDatetime
    challenge: OnboardingChallengeSummary


class OnboardingResponse(CamelModel):
    """Response payload matching src/services/onboarding.service.ts completeOnboarding."""

    id: str
    email: str
    username: str
    display_name: str | None = None
    primary_goal: str | None = None
    experience_level: str | None = None
    dietary_preferences: list[str] | None = None
    time_availability: str | None = None
    onboarding_completed: bool
    created_at: JsDatetime
    updated_at: JsDatetime
    participations: list[OnboardingParticipationSummary]
    participation: OnboardingParticipationSummary | None
    assigned_community_group_id: str
    assigned_challenge_id: str
