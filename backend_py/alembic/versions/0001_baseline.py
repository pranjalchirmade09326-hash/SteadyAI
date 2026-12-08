"""baseline

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-08 01:52:44.462785

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_POSTGRES_ENUMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ChallengeStatus", ("DRAFT", "ACTIVE", "COMPLETED", "ARCHIVED")),
    ("ParticipationStatus", ("JOINED", "COMPLETED", "DROPPED")),
    ("DailyParticipationStatus", ("COMPLETED", "PARTIAL", "SKIPPED")),
    ("ReactionType", ("LIKE", "CELEBRATE", "SUPPORT")),
    ("PostType", ("WIN", "QUESTION", "CHECK_IN")),
    ("PurchaseStatus", ("PENDING", "PAID", "FAILED", "REFUNDED")),
    ("CoachFeedbackStatus", ("REQUESTED", "IN_REVIEW", "RESPONDED", "CLOSED")),
    ("CoachAssignmentStatus", ("ACTIVE", "INACTIVE")),
    ("NotificationType", ("DAILY_CHECK_IN_REMINDER", "WEEKLY_REFLECTION", "COMMUNITY_REPLIES", "COACH_FEEDBACK")),
    ("NotificationDeliveryStatus", ("SENT", "SKIPPED", "FAILED")),
    ("HealthProvider", ("HEALTH_CONNECT",)),
    ("HealthConnectionStatus", ("ACTIVE", "REVOKED", "ERROR")),
    (
        "HealthRecordType",
        (
            "STEPS",
            "HEART_RATE",
            "SLEEP_SESSION",
            "WORKOUT",
            "WEIGHT",
            "HEIGHT",
            "BLOOD_GLUCOSE",
            "ACTIVE_ZONE_MINUTES",
            "HRV_RESTING",
            "RESTING_HEART_RATE",
            "BLOOD_PRESSURE",
            "OXYGEN_SATURATION",
            "RESPIRATORY_RATE",
            "BODY_TEMPERATURE",
            "VO2_MAX",
        ),
    ),
    ("SyncBatchStatus", ("STARTED", "COMPLETED", "FAILED")),
    ("UserRole", ("MEMBER", "COACH", "ADMIN")),
    ("NutritionInputType", ("TEXT", "IMAGE", "TEXT_AND_IMAGE")),
    ("NutritionEntryStatus", ("PENDING", "PROCESSED", "FAILED")),
    ("MealType", ("BREAKFAST", "LUNCH", "DINNER", "SNACK")),
    ("MealTemplateSource", ("CURATED", "USER_CREATED", "EXTERNAL")),
    ("NutritionMealContext", ("BEFORE_WORKOUT", "AFTER_WORKOUT", "REGULAR", "LATE_NIGHT")),
    ("NutritionDataSource", ("AI_TEXT", "AI_IMAGE", "MANUAL", "HEALTH_CONNECT_IMPORT")),
    ("ExerciseMediaType", ("GIF", "MP4", "IMAGE", "NONE")),
    ("AgentRunStatus", ("RUNNING", "SUCCESS", "FAILURE")),
    ("AgentEventType", ("TOOL_CALL", "TOOL_RESPONSE", "LLM_RESPONSE", "ERROR", "INFO")),
)


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    for enum_name, enum_values in _POSTGRES_ENUMS:
        postgresql.ENUM(*enum_values, name=enum_name, create_type=False).create(bind, checkfirst=True)
    op.create_table(
        "AgentDefinition",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("agentId", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.Text(), server_default=sa.text("'1.0.0'::text"), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("AgentDefinition_pkey")),
    )
    op.create_index("AgentDefinition_agentId_key", "AgentDefinition", ["agentId"], unique=True)
    op.create_table(
        "ExerciseMedia",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("normalizedName", sa.Text(), nullable=False),
        sa.Column("displayName", sa.Text(), nullable=False),
        sa.Column("thumbnailLabel", sa.Text(), nullable=True),
        sa.Column("mediaUrl", sa.Text(), nullable=True),
        sa.Column(
            "mediaType",
            postgresql.ENUM("GIF", "MP4", "IMAGE", "NONE", name="ExerciseMediaType", create_type=False),
            server_default=sa.text("'NONE'::\"ExerciseMediaType\""),
            nullable=False,
        ),
        sa.Column("gifUrl", sa.Text(), nullable=True),
        sa.Column("videoUrl", sa.Text(), nullable=True),
        sa.Column("demoUrl", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("ExerciseMedia_pkey")),
    )
    op.create_index("ExerciseMedia_normalizedName_key", "ExerciseMedia", ["normalizedName"], unique=True)
    op.create_table(
        "MealTemplate",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "mealType",
            postgresql.ENUM("BREAKFAST", "LUNCH", "DINNER", "SNACK", name="MealType", create_type=False),
            nullable=False,
        ),
        sa.Column("calories", sa.Integer(), nullable=False),
        sa.Column("proteinG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("carbsG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("fatG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("fiberG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("prepTimeMin", sa.Integer(), nullable=False),
        sa.Column("servings", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("goalTags", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("dietTags", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("cuisineTags", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("ingredients", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("imageUrl", sa.Text(), nullable=True),
        sa.Column("youtubeSearchQuery", sa.Text(), nullable=True),
        sa.Column("videoUrls", postgresql.ARRAY(sa.Text()), server_default=sa.text("ARRAY[]::TEXT[]"), nullable=True),
        sa.Column(
            "source",
            postgresql.ENUM("CURATED", "USER_CREATED", "EXTERNAL", name="MealTemplateSource", create_type=False),
            server_default=sa.text("'CURATED'::\"MealTemplateSource\""),
            nullable=False,
        ),
        sa.Column("isActive", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("MealTemplate_pkey")),
    )
    op.create_index("MealTemplate_calories_idx", "MealTemplate", ["calories"], unique=False)
    op.create_index("MealTemplate_isActive_source_idx", "MealTemplate", ["isActive", "source"], unique=False)
    op.create_index("MealTemplate_mealType_isActive_idx", "MealTemplate", ["mealType", "isActive"], unique=False)
    op.create_index("MealTemplate_proteinG_idx", "MealTemplate", ["proteinG"], unique=False)
    op.create_index("MealTemplate_slug_key", "MealTemplate", ["slug"], unique=True)
    op.create_table(
        "User",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("displayName", sa.Text(), nullable=True),
        sa.Column("primaryGoal", sa.Text(), nullable=True),
        sa.Column("experienceLevel", sa.Text(), nullable=True),
        sa.Column(
            "dietaryPreferences", postgresql.ARRAY(sa.Text()), server_default=sa.text("ARRAY[]::TEXT[]"), nullable=True
        ),
        sa.Column("timeAvailability", sa.Text(), nullable=True),
        sa.Column("onboardingCompleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.Column("passwordHash", sa.Text(), nullable=True),
        sa.Column(
            "role",
            postgresql.ENUM("MEMBER", "COACH", "ADMIN", name="UserRole", create_type=False),
            server_default=sa.text("'MEMBER'::\"UserRole\""),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("User_pkey")),
    )
    op.create_index("User_email_key", "User", ["email"], unique=True)
    op.create_index("User_username_key", "User", ["username"], unique=True)
    op.create_table(
        "AgentRun",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("agentDefinitionId", sa.Text(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM("RUNNING", "SUCCESS", "FAILURE", name="AgentRunStatus", create_type=False),
            server_default=sa.text("'RUNNING'::\"AgentRunStatus\""),
            nullable=False,
        ),
        sa.Column("input", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "startedAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("endedAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["agentDefinitionId"],
            ["AgentDefinition.id"],
            name=op.f("AgentRun_agentDefinitionId_fkey"),
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("AgentRun_userId_fkey"), onupdate="CASCADE", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("AgentRun_pkey")),
    )
    op.create_index(
        "AgentRun_agentDefinitionId_startedAt_idx", "AgentRun", ["agentDefinitionId", "startedAt"], unique=False
    )
    op.create_index("AgentRun_userId_startedAt_idx", "AgentRun", ["userId", "startedAt"], unique=False)
    op.create_table(
        "CommunityGroup",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ownerId", sa.Uuid(), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["ownerId"], ["User.id"], name=op.f("CommunityGroup_ownerId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("CommunityGroup_pkey")),
    )
    op.create_table(
        "NotificationDispatchLog",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "type",
            postgresql.ENUM(
                "DAILY_CHECK_IN_REMINDER",
                "WEEKLY_REFLECTION",
                "COMMUNITY_REPLIES",
                "COACH_FEEDBACK",
                name="NotificationType",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            postgresql.ENUM("SENT", "SKIPPED", "FAILED", name="NotificationDeliveryStatus", create_type=False),
            server_default=sa.text("'SENT'::\"NotificationDeliveryStatus\""),
            nullable=False,
        ),
        sa.Column("channel", sa.Text(), server_default=sa.text("'IN_APP'::text"), nullable=False),
        sa.Column("scheduledAtUtc", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.Column(
            "dispatchedAtUtc",
            postgresql.TIMESTAMP(precision=3),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("dedupeKey", sa.Text(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("NotificationDispatchLog_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NotificationDispatchLog_pkey")),
    )
    op.create_index("NotificationDispatchLog_dedupeKey_key", "NotificationDispatchLog", ["dedupeKey"], unique=True)
    op.create_index(
        "NotificationDispatchLog_userId_type_dispatchedAtUtc_idx",
        "NotificationDispatchLog",
        ["userId", "type", "dispatchedAtUtc"],
        unique=False,
    )
    op.create_table(
        "NutritionDailySummary",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("totalCalories", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("totalProteinG", sa.Numeric(precision=8, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("totalCarbsG", sa.Numeric(precision=8, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("totalFatG", sa.Numeric(precision=8, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("totalFiberG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("totalSodiumMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("totalSugarG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("waterMl", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("entryCount", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("calorieGoal", sa.Integer(), nullable=True),
        sa.Column("proteinGoalG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("goalMetAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("NutritionDailySummary_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NutritionDailySummary_pkey")),
    )
    op.create_index("NutritionDailySummary_userId_date_idx", "NutritionDailySummary", ["userId", "date"], unique=False)
    op.create_index("NutritionDailySummary_userId_date_key", "NutritionDailySummary", ["userId", "date"], unique=True)
    op.create_table(
        "NutritionEntry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "inputType",
            postgresql.ENUM("TEXT", "IMAGE", "TEXT_AND_IMAGE", name="NutritionInputType", create_type=False),
            nullable=False,
        ),
        sa.Column("rawText", sa.Text(), nullable=True),
        sa.Column("consumedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM("PENDING", "PROCESSED", "FAILED", name="NutritionEntryStatus", create_type=False),
            server_default=sa.text("'PENDING'::\"NutritionEntryStatus\""),
            nullable=False,
        ),
        sa.Column("totalCalories", sa.Integer(), nullable=True),
        sa.Column("totalProteinG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("totalCarbsG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("totalFatG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column(
            "mealType",
            postgresql.ENUM("BREAKFAST", "LUNCH", "DINNER", "SNACK", name="MealType", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "mealContext",
            postgresql.ENUM(
                "BEFORE_WORKOUT",
                "AFTER_WORKOUT",
                "REGULAR",
                "LATE_NIGHT",
                name="NutritionMealContext",
                create_type=False,
            ),
            nullable=True,
        ),
        sa.Column(
            "dataSource",
            postgresql.ENUM(
                "AI_TEXT", "AI_IMAGE", "MANUAL", "HEALTH_CONNECT_IMPORT", name="NutritionDataSource", create_type=False
            ),
            server_default=sa.text("'AI_TEXT'::\"NutritionDataSource\""),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("NutritionEntry_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NutritionEntry_pkey")),
    )
    op.create_index("NutritionEntry_status_idx", "NutritionEntry", ["status"], unique=False)
    op.create_index("NutritionEntry_userId_consumedAt_idx", "NutritionEntry", ["userId", "consumedAt"], unique=False)
    op.create_index("NutritionEntry_userId_mealType_idx", "NutritionEntry", ["userId", "mealType"], unique=False)
    op.create_table(
        "NutritionHealthCorrelation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("nutritionDate", sa.Date(), nullable=False),
        sa.Column("healthRecordId", sa.Uuid(), nullable=True),
        sa.Column("activityType", sa.Text(), nullable=True),
        sa.Column("caloriesBurned", sa.Integer(), nullable=True),
        sa.Column("netCalories", sa.Integer(), nullable=True),
        sa.Column("proteinAdequacy", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("hydrationScore", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("NutritionHealthCorrelation_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NutritionHealthCorrelation_pkey")),
    )
    op.create_index(
        "NutritionHealthCorrelation_userId_nutritionDate_idx",
        "NutritionHealthCorrelation",
        ["userId", "nutritionDate"],
        unique=False,
    )
    op.create_table(
        "Product",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("creatorId", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("priceCents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.Text(), server_default=sa.text("'USD'::text"), nullable=False),
        sa.Column("isActive", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["creatorId"], ["User.id"], name=op.f("Product_creatorId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("Product_pkey")),
    )
    op.create_table(
        "UserApiKeys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("geminiApiKey", sa.Text(), nullable=True),
        sa.Column("groqApiKey", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("UserApiKeys_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("UserApiKeys_pkey")),
    )
    op.create_index("UserApiKeys_userId_key", "UserApiKeys", ["userId"], unique=True)
    op.create_table(
        "UserHealthConnection",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "provider",
            postgresql.ENUM("HEALTH_CONNECT", name="HealthProvider", create_type=False),
            server_default=sa.text("'HEALTH_CONNECT'::\"HealthProvider\""),
            nullable=False,
        ),
        sa.Column(
            "status",
            postgresql.ENUM("ACTIVE", "REVOKED", "ERROR", name="HealthConnectionStatus", create_type=False),
            server_default=sa.text("'ACTIVE'::\"HealthConnectionStatus\""),
            nullable=False,
        ),
        sa.Column("grantedScopes", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("deviceInstallId", sa.Text(), nullable=False),
        sa.Column("lastSyncedAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column("lastCursor", sa.Text(), nullable=True),
        sa.Column("revokedAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("UserHealthConnection_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("UserHealthConnection_pkey")),
    )
    op.create_index(
        "UserHealthConnection_userId_provider_deviceInstallId_key",
        "UserHealthConnection",
        ["userId", "provider", "deviceInstallId"],
        unique=True,
    )
    op.create_index(
        "UserHealthConnection_userId_provider_idx", "UserHealthConnection", ["userId", "provider"], unique=False
    )
    op.create_table(
        "UserNotificationSettings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("dailyCheckInReminder", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("weeklyReflection", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("communityReplies", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("timezone", sa.Text(), server_default=sa.text("'UTC'::text"), nullable=False),
        sa.Column("dailyReminderHourLocal", sa.Integer(), server_default=sa.text("9"), nullable=False),
        sa.Column("weeklyReflectionDayLocal", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("weeklyReflectionHourLocal", sa.Integer(), server_default=sa.text("18"), nullable=False),
        sa.Column("communityReplyCooldownMinutes", sa.Integer(), server_default=sa.text("30"), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("UserNotificationSettings_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("UserNotificationSettings_pkey")),
    )
    op.create_index("UserNotificationSettings_timezone_idx", "UserNotificationSettings", ["timezone"], unique=False)
    op.create_index("UserNotificationSettings_userId_key", "UserNotificationSettings", ["userId"], unique=True)
    op.create_table(
        "UserNutritionGoal",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("dailyCalorieTarget", sa.Integer(), server_default=sa.text("2000"), nullable=False),
        sa.Column("dailyProteinG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("dailyCarbsG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("dailyFatG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("dailyFiberG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("dailyWaterMl", sa.Integer(), server_default=sa.text("2000"), nullable=False),
        sa.Column("dailySugarG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("dailySodiumMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("dailyCholesterolMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("trackingMode", sa.Text(), server_default=sa.text("'basic'::text"), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("UserNutritionGoal_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("UserNutritionGoal_pkey")),
    )
    op.create_index("UserNutritionGoal_userId_key", "UserNutritionGoal", ["userId"], unique=True)
    op.create_table(
        "WaterIntakeLog",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("amountMl", sa.Integer(), nullable=False),
        sa.Column(
            "loggedAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("WaterIntakeLog_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("WaterIntakeLog_pkey")),
    )
    op.create_index("WaterIntakeLog_userId_loggedAt_idx", "WaterIntakeLog", ["userId", "loggedAt"], unique=False)
    op.create_table(
        "Workspace",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("ownerId", sa.Uuid(), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["ownerId"], ["User.id"], name=op.f("Workspace_ownerId_fkey"), onupdate="CASCADE", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("Workspace_pkey")),
    )
    op.create_table(
        "AgentEvent",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("runId", sa.Text(), nullable=False),
        sa.Column(
            "type",
            postgresql.ENUM(
                "TOOL_CALL", "TOOL_RESPONSE", "LLM_RESPONSE", "ERROR", "INFO", name="AgentEventType", create_type=False
            ),
            nullable=False,
        ),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["runId"], ["AgentRun.id"], name=op.f("AgentEvent_runId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("AgentEvent_pkey")),
    )
    op.create_index("AgentEvent_runId_createdAt_idx", "AgentEvent", ["runId", "createdAt"], unique=False)
    op.create_table(
        "Challenge",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("groupId", sa.Uuid(), nullable=False),
        sa.Column("creatorId", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("dailyTaskDescription", sa.Text(), nullable=True),
        sa.Column("startsAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column("endsAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("DRAFT", "ACTIVE", "COMPLETED", "ARCHIVED", name="ChallengeStatus", create_type=False),
            server_default=sa.text("'DRAFT'::\"ChallengeStatus\""),
            nullable=False,
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["creatorId"], ["User.id"], name=op.f("Challenge_creatorId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["groupId"],
            ["CommunityGroup.id"],
            name=op.f("Challenge_groupId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("Challenge_pkey")),
    )
    op.create_table(
        "CoachAssignment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("coachId", sa.Uuid(), nullable=False),
        sa.Column("memberId", sa.Uuid(), nullable=False),
        sa.Column("workspaceId", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("ACTIVE", "INACTIVE", name="CoachAssignmentStatus", create_type=False),
            server_default=sa.text("'ACTIVE'::\"CoachAssignmentStatus\""),
            nullable=False,
        ),
        sa.Column(
            "assignedAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["coachId"], ["User.id"], name=op.f("CoachAssignment_coachId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["memberId"],
            ["User.id"],
            name=op.f("CoachAssignment_memberId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspaceId"],
            ["Workspace.id"],
            name=op.f("CoachAssignment_workspaceId_fkey"),
            onupdate="CASCADE",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("CoachAssignment_pkey")),
    )
    op.create_index("CoachAssignment_coachId_memberId_key", "CoachAssignment", ["coachId", "memberId"], unique=True)
    op.create_index("CoachAssignment_coachId_status_idx", "CoachAssignment", ["coachId", "status"], unique=False)
    op.create_index("CoachAssignment_memberId_status_idx", "CoachAssignment", ["memberId", "status"], unique=False)
    op.create_index("CoachAssignment_workspaceId_idx", "CoachAssignment", ["workspaceId"], unique=False)
    op.create_table(
        "HealthSyncBatch",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("connectionId", sa.Uuid(), nullable=False),
        sa.Column(
            "startedAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("completedAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("STARTED", "COMPLETED", "FAILED", name="SyncBatchStatus", create_type=False),
            server_default=sa.text("'STARTED'::\"SyncBatchStatus\""),
            nullable=False,
        ),
        sa.Column("recordsReceived", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("errorMessage", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["connectionId"],
            ["UserHealthConnection.id"],
            name=op.f("HealthSyncBatch_connectionId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("HealthSyncBatch_pkey")),
    )
    op.create_index(
        "HealthSyncBatch_connectionId_startedAt_idx", "HealthSyncBatch", ["connectionId", "startedAt"], unique=False
    )
    op.create_table(
        "NutritionAiAnalysis",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("entryId", sa.Uuid(), nullable=False),
        sa.Column("modelName", sa.Text(), nullable=False),
        sa.Column("modelVersion", sa.Text(), nullable=True),
        sa.Column("promptVersion", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("PENDING", "PROCESSED", "FAILED", name="NutritionEntryStatus", create_type=False),
            server_default=sa.text("'PROCESSED'::\"NutritionEntryStatus\""),
            nullable=False,
        ),
        sa.Column("confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("rawResponse", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("errorMessage", sa.Text(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["entryId"],
            ["NutritionEntry.id"],
            name=op.f("NutritionAiAnalysis_entryId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NutritionAiAnalysis_pkey")),
    )
    op.create_index(
        "NutritionAiAnalysis_entryId_createdAt_idx", "NutritionAiAnalysis", ["entryId", "createdAt"], unique=False
    )
    op.create_table(
        "NutritionImage",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("entryId", sa.Uuid(), nullable=False),
        sa.Column("storageUrl", sa.Text(), nullable=False),
        sa.Column("mimeType", sa.Text(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["entryId"],
            ["NutritionEntry.id"],
            name=op.f("NutritionImage_entryId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NutritionImage_pkey")),
    )
    op.create_table(
        "NutritionItem",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("entryId", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("calories", sa.Integer(), nullable=False),
        sa.Column("proteinG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("carbsG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("fatG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("fiberG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("sodiumMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("sugarG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("saturatedFatG", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("cholesterolMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("potassiumMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("vitaminCMg", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("ironMg", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("calciumMg", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("glycemicIndex", sa.Integer(), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["entryId"],
            ["NutritionEntry.id"],
            name=op.f("NutritionItem_entryId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("NutritionItem_pkey")),
    )
    op.create_index("NutritionItem_entryId_idx", "NutritionItem", ["entryId"], unique=False)
    op.create_table(
        "Purchase",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("buyerId", sa.Uuid(), nullable=False),
        sa.Column("productId", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("totalCents", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM("PENDING", "PAID", "FAILED", "REFUNDED", name="PurchaseStatus", create_type=False),
            server_default=sa.text("'PENDING'::\"PurchaseStatus\""),
            nullable=False,
        ),
        sa.Column(
            "purchasedAt",
            postgresql.TIMESTAMP(precision=3),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["buyerId"], ["User.id"], name=op.f("Purchase_buyerId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["productId"], ["Product.id"], name=op.f("Purchase_productId_fkey"), onupdate="CASCADE", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("Purchase_pkey")),
    )
    op.create_table(
        "WorkspaceMember",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("workspaceId", sa.Text(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "role", postgresql.ENUM("MEMBER", "COACH", "ADMIN", name="UserRole", create_type=False), nullable=False
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("WorkspaceMember_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspaceId"],
            ["Workspace.id"],
            name=op.f("WorkspaceMember_workspaceId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("WorkspaceMember_pkey")),
    )
    op.create_index("WorkspaceMember_workspaceId_userId_key", "WorkspaceMember", ["workspaceId", "userId"], unique=True)
    op.create_table(
        "ChallengeParticipation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("challengeId", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM("JOINED", "COMPLETED", "DROPPED", name="ParticipationStatus", create_type=False),
            server_default=sa.text("'JOINED'::\"ParticipationStatus\""),
            nullable=False,
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["challengeId"],
            ["Challenge.id"],
            name=op.f("ChallengeParticipation_challengeId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("ChallengeParticipation_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("ChallengeParticipation_pkey")),
    )
    op.create_index(
        "ChallengeParticipation_challengeId_userId_key",
        "ChallengeParticipation",
        ["challengeId", "userId"],
        unique=True,
    )
    op.create_index("ChallengeParticipation_userId_idx", "ChallengeParticipation", ["userId"], unique=False)
    op.create_table(
        "CoachFeedbackRequest",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("productId", sa.Uuid(), nullable=False),
        sa.Column("purchaseId", sa.Uuid(), nullable=True),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("preferredOutcome", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(
                "REQUESTED", "IN_REVIEW", "RESPONDED", "CLOSED", name="CoachFeedbackStatus", create_type=False
            ),
            server_default=sa.text("'REQUESTED'::\"CoachFeedbackStatus\""),
            nullable=False,
        ),
        sa.Column("coachReply", sa.Text(), nullable=True),
        sa.Column("respondedAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["productId"],
            ["Product.id"],
            name=op.f("CoachFeedbackRequest_productId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["purchaseId"],
            ["Purchase.id"],
            name=op.f("CoachFeedbackRequest_purchaseId_fkey"),
            onupdate="CASCADE",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["userId"],
            ["User.id"],
            name=op.f("CoachFeedbackRequest_userId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("CoachFeedbackRequest_pkey")),
    )
    op.create_index(
        "CoachFeedbackRequest_status_createdAt_idx", "CoachFeedbackRequest", ["status", "createdAt"], unique=False
    )
    op.create_index(
        "CoachFeedbackRequest_userId_createdAt_idx", "CoachFeedbackRequest", ["userId", "createdAt"], unique=False
    )
    op.create_table(
        "HealthRecord",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column("connectionId", sa.Uuid(), nullable=False),
        sa.Column("syncBatchId", sa.Uuid(), nullable=True),
        sa.Column("externalRecordId", sa.Text(), nullable=False),
        sa.Column(
            "type",
            postgresql.ENUM(
                "STEPS",
                "HEART_RATE",
                "SLEEP_SESSION",
                "WORKOUT",
                "WEIGHT",
                "HEIGHT",
                "BLOOD_GLUCOSE",
                "ACTIVE_ZONE_MINUTES",
                "HRV_RESTING",
                "RESTING_HEART_RATE",
                "BLOOD_PRESSURE",
                "OXYGEN_SATURATION",
                "RESPIRATORY_RATE",
                "BODY_TEMPERATURE",
                "VO2_MAX",
                name="HealthRecordType",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("startTime", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.Column("endTime", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column("value", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("sourceApp", sa.Text(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("sourceUpdatedAt", postgresql.TIMESTAMP(precision=3), nullable=True),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["connectionId"],
            ["UserHealthConnection.id"],
            name=op.f("HealthRecord_connectionId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["syncBatchId"],
            ["HealthSyncBatch.id"],
            name=op.f("HealthRecord_syncBatchId_fkey"),
            onupdate="CASCADE",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("HealthRecord_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("HealthRecord_pkey")),
    )
    op.create_index(
        "HealthRecord_connectionId_externalRecordId_type_key",
        "HealthRecord",
        ["connectionId", "externalRecordId", "type"],
        unique=True,
    )
    op.create_index(
        "HealthRecord_userId_type_startTime_idx", "HealthRecord", ["userId", "type", "startTime"], unique=False
    )
    op.create_table(
        "Post",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("authorId", sa.Uuid(), nullable=False),
        sa.Column("groupId", sa.Uuid(), nullable=False),
        sa.Column("challengeId", sa.Uuid(), nullable=True),
        sa.Column("parentPostId", sa.Uuid(), nullable=True),
        sa.Column(
            "type", postgresql.ENUM("WIN", "QUESTION", "CHECK_IN", name="PostType", create_type=False), nullable=False
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["authorId"], ["User.id"], name=op.f("Post_authorId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["challengeId"],
            ["Challenge.id"],
            name=op.f("Post_challengeId_fkey"),
            onupdate="CASCADE",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["groupId"], ["CommunityGroup.id"], name=op.f("Post_groupId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["parentPostId"], ["Post.id"], name=op.f("Post_parentPostId_fkey"), onupdate="CASCADE", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("Post_pkey")),
    )
    op.create_index("Post_parentPostId_idx", "Post", ["parentPostId"], unique=False)
    op.create_table(
        "ChallengeCheckIn",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("challengeId", sa.Uuid(), nullable=False),
        sa.Column("participationId", sa.Uuid(), nullable=False),
        sa.Column("checkInDate", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.Column(
            "participationStatus",
            postgresql.ENUM("COMPLETED", "PARTIAL", "SKIPPED", name="DailyParticipationStatus", create_type=False),
            nullable=False,
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["challengeId"],
            ["Challenge.id"],
            name=op.f("ChallengeCheckIn_challengeId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["participationId"],
            ["ChallengeParticipation.id"],
            name=op.f("ChallengeCheckIn_participationId_fkey"),
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("ChallengeCheckIn_pkey")),
    )
    op.create_index(
        "ChallengeCheckIn_challengeId_checkInDate_idx", "ChallengeCheckIn", ["challengeId", "checkInDate"], unique=False
    )
    op.create_index(
        "ChallengeCheckIn_participationId_checkInDate_key",
        "ChallengeCheckIn",
        ["participationId", "checkInDate"],
        unique=True,
    )
    op.create_table(
        "Reaction",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("postId", sa.Uuid(), nullable=False),
        sa.Column("userId", sa.Uuid(), nullable=False),
        sa.Column(
            "type",
            postgresql.ENUM("LIKE", "CELEBRATE", "SUPPORT", name="ReactionType", create_type=False),
            server_default=sa.text("'LIKE'::\"ReactionType\""),
            nullable=False,
        ),
        sa.Column(
            "createdAt", postgresql.TIMESTAMP(precision=3), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.Column("updatedAt", postgresql.TIMESTAMP(precision=3), nullable=False),
        sa.ForeignKeyConstraint(
            ["postId"], ["Post.id"], name=op.f("Reaction_postId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["userId"], ["User.id"], name=op.f("Reaction_userId_fkey"), onupdate="CASCADE", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("Reaction_pkey")),
    )
    op.create_index("Reaction_postId_userId_key", "Reaction", ["postId", "userId"], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("Reaction_postId_userId_key", table_name="Reaction")
    op.drop_table("Reaction")
    op.drop_index("ChallengeCheckIn_participationId_checkInDate_key", table_name="ChallengeCheckIn")
    op.drop_index("ChallengeCheckIn_challengeId_checkInDate_idx", table_name="ChallengeCheckIn")
    op.drop_table("ChallengeCheckIn")
    op.drop_index("Post_parentPostId_idx", table_name="Post")
    op.drop_table("Post")
    op.drop_index("HealthRecord_userId_type_startTime_idx", table_name="HealthRecord")
    op.drop_index("HealthRecord_connectionId_externalRecordId_type_key", table_name="HealthRecord")
    op.drop_table("HealthRecord")
    op.drop_index("CoachFeedbackRequest_userId_createdAt_idx", table_name="CoachFeedbackRequest")
    op.drop_index("CoachFeedbackRequest_status_createdAt_idx", table_name="CoachFeedbackRequest")
    op.drop_table("CoachFeedbackRequest")
    op.drop_index("ChallengeParticipation_userId_idx", table_name="ChallengeParticipation")
    op.drop_index("ChallengeParticipation_challengeId_userId_key", table_name="ChallengeParticipation")
    op.drop_table("ChallengeParticipation")
    op.drop_index("WorkspaceMember_workspaceId_userId_key", table_name="WorkspaceMember")
    op.drop_table("WorkspaceMember")
    op.drop_table("Purchase")
    op.drop_index("NutritionItem_entryId_idx", table_name="NutritionItem")
    op.drop_table("NutritionItem")
    op.drop_table("NutritionImage")
    op.drop_index("NutritionAiAnalysis_entryId_createdAt_idx", table_name="NutritionAiAnalysis")
    op.drop_table("NutritionAiAnalysis")
    op.drop_index("HealthSyncBatch_connectionId_startedAt_idx", table_name="HealthSyncBatch")
    op.drop_table("HealthSyncBatch")
    op.drop_index("CoachAssignment_workspaceId_idx", table_name="CoachAssignment")
    op.drop_index("CoachAssignment_memberId_status_idx", table_name="CoachAssignment")
    op.drop_index("CoachAssignment_coachId_status_idx", table_name="CoachAssignment")
    op.drop_index("CoachAssignment_coachId_memberId_key", table_name="CoachAssignment")
    op.drop_table("CoachAssignment")
    op.drop_table("Challenge")
    op.drop_index("AgentEvent_runId_createdAt_idx", table_name="AgentEvent")
    op.drop_table("AgentEvent")
    op.drop_table("Workspace")
    op.drop_index("WaterIntakeLog_userId_loggedAt_idx", table_name="WaterIntakeLog")
    op.drop_table("WaterIntakeLog")
    op.drop_index("UserNutritionGoal_userId_key", table_name="UserNutritionGoal")
    op.drop_table("UserNutritionGoal")
    op.drop_index("UserNotificationSettings_userId_key", table_name="UserNotificationSettings")
    op.drop_index("UserNotificationSettings_timezone_idx", table_name="UserNotificationSettings")
    op.drop_table("UserNotificationSettings")
    op.drop_index("UserHealthConnection_userId_provider_idx", table_name="UserHealthConnection")
    op.drop_index("UserHealthConnection_userId_provider_deviceInstallId_key", table_name="UserHealthConnection")
    op.drop_table("UserHealthConnection")
    op.drop_index("UserApiKeys_userId_key", table_name="UserApiKeys")
    op.drop_table("UserApiKeys")
    op.drop_table("Product")
    op.drop_index("NutritionHealthCorrelation_userId_nutritionDate_idx", table_name="NutritionHealthCorrelation")
    op.drop_table("NutritionHealthCorrelation")
    op.drop_index("NutritionEntry_userId_mealType_idx", table_name="NutritionEntry")
    op.drop_index("NutritionEntry_userId_consumedAt_idx", table_name="NutritionEntry")
    op.drop_index("NutritionEntry_status_idx", table_name="NutritionEntry")
    op.drop_table("NutritionEntry")
    op.drop_index("NutritionDailySummary_userId_date_key", table_name="NutritionDailySummary")
    op.drop_index("NutritionDailySummary_userId_date_idx", table_name="NutritionDailySummary")
    op.drop_table("NutritionDailySummary")
    op.drop_index("NotificationDispatchLog_userId_type_dispatchedAtUtc_idx", table_name="NotificationDispatchLog")
    op.drop_index("NotificationDispatchLog_dedupeKey_key", table_name="NotificationDispatchLog")
    op.drop_table("NotificationDispatchLog")
    op.drop_table("CommunityGroup")
    op.drop_index("AgentRun_userId_startedAt_idx", table_name="AgentRun")
    op.drop_index("AgentRun_agentDefinitionId_startedAt_idx", table_name="AgentRun")
    op.drop_table("AgentRun")
    op.drop_index("User_username_key", table_name="User")
    op.drop_index("User_email_key", table_name="User")
    op.drop_table("User")
    op.drop_index("MealTemplate_slug_key", table_name="MealTemplate")
    op.drop_index("MealTemplate_proteinG_idx", table_name="MealTemplate")
    op.drop_index("MealTemplate_mealType_isActive_idx", table_name="MealTemplate")
    op.drop_index("MealTemplate_isActive_source_idx", table_name="MealTemplate")
    op.drop_index("MealTemplate_calories_idx", table_name="MealTemplate")
    op.drop_table("MealTemplate")
    op.drop_index("ExerciseMedia_normalizedName_key", table_name="ExerciseMedia")
    op.drop_table("ExerciseMedia")
    op.drop_index("AgentDefinition_agentId_key", table_name="AgentDefinition")
    op.drop_table("AgentDefinition")

    bind = op.get_bind()
    for enum_name, enum_values in reversed(_POSTGRES_ENUMS):
        postgresql.ENUM(*enum_values, name=enum_name, create_type=False).drop(bind, checkfirst=True)
