from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncConnection

from app.core import timeutil

ANCHOR_UTC_DATE = dt.date(2026, 12, 7)
SEED_SQL_PATH = Path(__file__).resolve().parent / "seed.sql"

# Reverse dependency order matching 0001_baseline.py + 0002_origin_main_catchup.py; preserves migration ledger tables.
ALL_DOMAIN_TABLES: tuple[str, ...] = (
    "AssistantMessage",
    "AssistantConversation",
    "StoreOrderItem",
    "StoreOrder",
    "CartItem",
    "WishlistItem",
    "DailyWellnessCheckIn",
    "Reaction",
    "ChallengeCheckIn",
    "Post",
    "HealthRecord",
    "CoachFeedbackRequest",
    "ChallengeParticipation",
    "WorkspaceMember",
    "Purchase",
    "NutritionItem",
    "NutritionImage",
    "NutritionAiAnalysis",
    "HealthSyncBatch",
    "CoachAssignment",
    "Challenge",
    "AgentEvent",
    "Workspace",
    "WaterIntakeLog",
    "UserNutritionGoal",
    "UserNotificationSettings",
    "UserHealthConnection",
    "UserApiKeys",
    "Product",
    "NutritionHealthCorrelation",
    "NutritionEntry",
    "NutritionDailySummary",
    "NotificationDispatchLog",
    "CommunityGroup",
    "AgentRun",
    "User",
    "MealTemplate",
    "ExerciseMedia",
    "AgentDefinition",
)

_TIMESTAMP_SHIFT_TABLES: dict[str, tuple[str, ...]] = {
    "User": ("createdAt", "updatedAt"),
    "Workspace": ("createdAt", "updatedAt"),
    "WorkspaceMember": ("createdAt",),
    "CoachAssignment": ("assignedAt", "createdAt", "updatedAt"),
    "CommunityGroup": ("createdAt", "updatedAt"),
    "Challenge": ("startsAt", "endsAt", "createdAt", "updatedAt"),
    "ChallengeParticipation": ("createdAt", "updatedAt"),
    "ChallengeCheckIn": ("checkInDate", "createdAt", "updatedAt"),
    "NutritionEntry": ("consumedAt", "createdAt", "updatedAt"),
    "NutritionItem": ("createdAt", "updatedAt"),
    "NutritionAiAnalysis": ("createdAt", "updatedAt"),
    "UserNutritionGoal": ("createdAt", "updatedAt"),
    "NutritionDailySummary": ("goalMetAt", "createdAt", "updatedAt"),
    "WaterIntakeLog": ("loggedAt", "createdAt", "updatedAt"),
    "UserHealthConnection": ("lastSyncedAt", "revokedAt", "createdAt", "updatedAt"),
    "HealthSyncBatch": ("startedAt", "completedAt", "createdAt", "updatedAt"),
    "HealthRecord": ("startTime", "endTime", "sourceUpdatedAt", "createdAt", "updatedAt"),
    "Post": ("createdAt", "updatedAt"),
    "Reaction": ("createdAt", "updatedAt"),
    "Product": ("createdAt", "updatedAt"),
    "Purchase": ("purchasedAt", "createdAt", "updatedAt"),
    "CoachFeedbackRequest": ("respondedAt", "createdAt", "updatedAt"),
    "NotificationDispatchLog": ("scheduledAtUtc", "dispatchedAtUtc", "createdAt", "updatedAt"),
    "ExerciseMedia": ("createdAt", "updatedAt"),
    "AgentDefinition": ("createdAt", "updatedAt"),
    "AgentRun": ("startedAt", "endedAt", "createdAt", "updatedAt"),
    "AgentEvent": ("createdAt",),
    "DailyWellnessCheckIn": ("createdAt", "updatedAt"),
    "StoreOrder": ("createdAt", "updatedAt"),
    "CartItem": ("createdAt", "updatedAt"),
    "WishlistItem": ("createdAt",),
    "AssistantConversation": ("createdAt", "updatedAt"),
    "AssistantMessage": ("createdAt",),
}

_DATE_SHIFT_TABLES: dict[str, tuple[str, ...]] = {
    "NutritionDailySummary": ("date",),
    "NutritionHealthCorrelation": ("nutritionDate",),
    "DailyWellnessCheckIn": ("checkInDate", "entryDate"),
}


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL text into individual statements while stripping single-line SQL comments."""
    cleaned_lines = [line for line in sql_text.splitlines() if not line.lstrip().startswith("--")]
    cleaned_sql = "\n".join(cleaned_lines)
    # Seed file contains simple INSERT literals with no semicolons inside string literals.
    return [stmt.strip() for stmt in re.split(r";\s*(?=\n|$)", cleaned_sql) if stmt.strip()]


async def clear_domain_tables(conn: AsyncConnection) -> None:
    """Truncate all 39 domain tables while preserving alembic_version and _prisma_migrations."""
    quoted = ", ".join(f'"{table}"' for table in ALL_DOMAIN_TABLES)
    await conn.exec_driver_sql(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE")


async def shift_seed_dates_to_date(conn: AsyncConnection, target_utc_date: dt.date) -> int:
    """Shift fixed anchor timestamps and dates to align with target_utc_date."""
    delta_days = (target_utc_date - ANCHOR_UTC_DATE).days
    if delta_days == 0:
        return 0

    interval_literal = f"{delta_days} days"
    for table, cols in _TIMESTAMP_SHIFT_TABLES.items():
        assignments = ", ".join(
            f'"{col}" = "{col}" + INTERVAL \'{interval_literal}\'' for col in cols
        )
        await conn.exec_driver_sql(f'UPDATE "{table}" SET {assignments}')

    for table, cols in _DATE_SHIFT_TABLES.items():
        assignments = ", ".join(f'"{col}" = ("{col}" + {delta_days})' for col in cols)
        await conn.exec_driver_sql(f'UPDATE "{table}" SET {assignments}')

    return delta_days


async def reset_and_load_seed(conn: AsyncConnection, target_utc_date: dt.date | None = None) -> dt.date:
    """Truncate domain tables, load backend_py/tests/seed.sql, and shift relative to UTC today."""
    resolved_date = target_utc_date or timeutil.utc_now().date()
    await clear_domain_tables(conn)
    for stmt in _split_sql_statements(SEED_SQL_PATH.read_text(encoding="utf-8")):
        await conn.exec_driver_sql(stmt)
    await shift_seed_dates_to_date(conn, resolved_date)
    return resolved_date
