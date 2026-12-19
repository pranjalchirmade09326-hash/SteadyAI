from __future__ import annotations

from enum import StrEnum

import sqlalchemy as sa


class ChallengeStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    ARCHIVED = "ARCHIVED"


class ParticipationStatus(StrEnum):
    JOINED = "JOINED"
    COMPLETED = "COMPLETED"
    DROPPED = "DROPPED"


class DailyParticipationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    SKIPPED = "SKIPPED"


class ReactionType(StrEnum):
    LIKE = "LIKE"
    CELEBRATE = "CELEBRATE"
    SUPPORT = "SUPPORT"


class PostType(StrEnum):
    WIN = "WIN"
    QUESTION = "QUESTION"
    CHECK_IN = "CHECK_IN"


class PurchaseStatus(StrEnum):
    PENDING = "PENDING"
    PAID = "PAID"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class StoreOrderStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    PROCESSING = "PROCESSING"
    SHIPPED = "SHIPPED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class AssistantMessageRole(StrEnum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"


class CoachFeedbackStatus(StrEnum):
    REQUESTED = "REQUESTED"
    IN_REVIEW = "IN_REVIEW"
    RESPONDED = "RESPONDED"
    CLOSED = "CLOSED"


class CoachAssignmentStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class NotificationType(StrEnum):
    DAILY_CHECK_IN_REMINDER = "DAILY_CHECK_IN_REMINDER"
    WEEKLY_REFLECTION = "WEEKLY_REFLECTION"
    COMMUNITY_REPLIES = "COMMUNITY_REPLIES"
    COACH_FEEDBACK = "COACH_FEEDBACK"


class NotificationDeliveryStatus(StrEnum):
    SENT = "SENT"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class HealthProvider(StrEnum):
    HEALTH_CONNECT = "HEALTH_CONNECT"


class HealthConnectionStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"
    ERROR = "ERROR"


class HealthRecordType(StrEnum):
    STEPS = "STEPS"
    HEART_RATE = "HEART_RATE"
    SLEEP_SESSION = "SLEEP_SESSION"
    WORKOUT = "WORKOUT"
    WEIGHT = "WEIGHT"
    HEIGHT = "HEIGHT"
    BLOOD_GLUCOSE = "BLOOD_GLUCOSE"
    ACTIVE_ZONE_MINUTES = "ACTIVE_ZONE_MINUTES"
    HRV_RESTING = "HRV_RESTING"
    RESTING_HEART_RATE = "RESTING_HEART_RATE"
    BLOOD_PRESSURE = "BLOOD_PRESSURE"
    OXYGEN_SATURATION = "OXYGEN_SATURATION"
    RESPIRATORY_RATE = "RESPIRATORY_RATE"
    BODY_TEMPERATURE = "BODY_TEMPERATURE"
    VO2_MAX = "VO2_MAX"


class SyncBatchStatus(StrEnum):
    STARTED = "STARTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class UserRole(StrEnum):
    MEMBER = "MEMBER"
    COACH = "COACH"
    ADMIN = "ADMIN"


class NutritionInputType(StrEnum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    TEXT_AND_IMAGE = "TEXT_AND_IMAGE"


class NutritionEntryStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"


class MealType(StrEnum):
    BREAKFAST = "BREAKFAST"
    LUNCH = "LUNCH"
    DINNER = "DINNER"
    SNACK = "SNACK"


class MealTemplateSource(StrEnum):
    CURATED = "CURATED"
    USER_CREATED = "USER_CREATED"
    EXTERNAL = "EXTERNAL"


class NutritionMealContext(StrEnum):
    BEFORE_WORKOUT = "BEFORE_WORKOUT"
    AFTER_WORKOUT = "AFTER_WORKOUT"
    REGULAR = "REGULAR"
    LATE_NIGHT = "LATE_NIGHT"


class NutritionDataSource(StrEnum):
    AI_TEXT = "AI_TEXT"
    AI_IMAGE = "AI_IMAGE"
    MANUAL = "MANUAL"
    HEALTH_CONNECT_IMPORT = "HEALTH_CONNECT_IMPORT"


class ExerciseMediaType(StrEnum):
    GIF = "GIF"
    MP4 = "MP4"
    IMAGE = "IMAGE"
    NONE = "NONE"


class AgentRunStatus(StrEnum):
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"


class AgentEventType(StrEnum):
    TOOL_CALL = "TOOL_CALL"
    TOOL_RESPONSE = "TOOL_RESPONSE"
    LLM_RESPONSE = "LLM_RESPONSE"
    ERROR = "ERROR"
    INFO = "INFO"


ALL_POSTGRES_ENUMS: tuple[tuple[str, type[StrEnum]], ...] = (
    ("ChallengeStatus", ChallengeStatus),
    ("ParticipationStatus", ParticipationStatus),
    ("DailyParticipationStatus", DailyParticipationStatus),
    ("ReactionType", ReactionType),
    ("PostType", PostType),
    ("PurchaseStatus", PurchaseStatus),
    ("StoreOrderStatus", StoreOrderStatus),
    ("AssistantMessageRole", AssistantMessageRole),
    ("CoachFeedbackStatus", CoachFeedbackStatus),
    ("CoachAssignmentStatus", CoachAssignmentStatus),
    ("NotificationType", NotificationType),
    ("NotificationDeliveryStatus", NotificationDeliveryStatus),
    ("HealthProvider", HealthProvider),
    ("HealthConnectionStatus", HealthConnectionStatus),
    ("HealthRecordType", HealthRecordType),
    ("SyncBatchStatus", SyncBatchStatus),
    ("UserRole", UserRole),
    ("NutritionInputType", NutritionInputType),
    ("NutritionEntryStatus", NutritionEntryStatus),
    ("MealType", MealType),
    ("MealTemplateSource", MealTemplateSource),
    ("NutritionMealContext", NutritionMealContext),
    ("NutritionDataSource", NutritionDataSource),
    ("ExerciseMediaType", ExerciseMediaType),
    ("AgentRunStatus", AgentRunStatus),
    ("AgentEventType", AgentEventType),
)


def pg_enum(enum_cls: type[StrEnum], prisma_name: str) -> sa.Enum:
    """Create a SQLAlchemy Enum mapped to an existing native Postgres enum type."""
    return sa.Enum(
        enum_cls,
        name=prisma_name,
        native_enum=True,
        create_type=False,
        values_callable=lambda e: [member.value for member in e],
    )
