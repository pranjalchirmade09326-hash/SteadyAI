from __future__ import annotations

from app.models.agent import AgentDefinition, AgentEvent, AgentRun, AssistantConversation, AssistantMessage
from app.models.base import Base
from app.models.challenge import Challenge, ChallengeCheckIn, ChallengeParticipation, CommunityGroup
from app.models.check_in import DailyWellnessCheckIn
from app.models.community import Post, Reaction
from app.models.exercise import ExerciseMedia
from app.models.health import HealthRecord, HealthSyncBatch, UserHealthConnection
from app.models.notification import NotificationDispatchLog, UserNotificationSettings
from app.models.nutrition import (
    MealTemplate,
    NutritionAiAnalysis,
    NutritionDailySummary,
    NutritionEntry,
    NutritionHealthCorrelation,
    NutritionImage,
    NutritionItem,
    UserNutritionGoal,
    WaterIntakeLog,
)
from app.models.store import (
    CoachFeedbackRequest,
    Product,
    Purchase,
    StoreCartItem,
    StoreOrder,
    StoreOrderItem,
    WishlistItem,
)
from app.models.user import CoachAssignment, User, UserApiKeys, Workspace, WorkspaceMember

__all__ = [
    "AgentDefinition",
    "AgentEvent",
    "AgentRun",
    "AssistantConversation",
    "AssistantMessage",
    "Base",
    "Challenge",
    "ChallengeCheckIn",
    "ChallengeParticipation",
    "CoachAssignment",
    "CoachFeedbackRequest",
    "CommunityGroup",
    "DailyWellnessCheckIn",
    "ExerciseMedia",
    "HealthRecord",
    "HealthSyncBatch",
    "MealTemplate",
    "NotificationDispatchLog",
    "NutritionAiAnalysis",
    "NutritionDailySummary",
    "NutritionEntry",
    "NutritionHealthCorrelation",
    "NutritionImage",
    "NutritionItem",
    "Post",
    "Product",
    "Purchase",
    "Reaction",
    "StoreCartItem",
    "StoreOrder",
    "StoreOrderItem",
    "User",
    "UserApiKeys",
    "UserHealthConnection",
    "UserNotificationSettings",
    "UserNutritionGoal",
    "WaterIntakeLog",
    "WishlistItem",
    "Workspace",
    "WorkspaceMember",
]
