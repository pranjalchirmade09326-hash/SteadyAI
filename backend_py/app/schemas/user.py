from __future__ import annotations

import uuid

from app.schemas.common import CamelModel


class NotificationPreferencesSchema(CamelModel):
    daily_check_in_reminder: bool
    weekly_reflection: bool
    community_replies: bool
    email_notifications: bool
    push_notifications: bool
    challenge_updates: bool
    ai_recommendations: bool


class UserSettingsResponse(CamelModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    avatar_url: str | None
    age: int | None
    primary_goal: str | None
    experience_level: str | None
    activity_level: str | None
    time_availability: str | None
    dietary_preferences: list[str] | None
    wellness_interests: list[str]
    share_health_data: bool
    personalized_recommendations: bool
    notification_settings: NotificationPreferencesSchema | None
    notifications: NotificationPreferencesSchema | None


class SimpleMessageResponse(CamelModel):
    message: str
