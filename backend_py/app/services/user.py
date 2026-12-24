from __future__ import annotations

import re
import uuid
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, null, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.core.security import hash_password, verify_password
from app.models.agent import AssistantConversation
from app.models.check_in import DailyWellnessCheckIn
from app.models.health import HealthRecord, UserHealthConnection
from app.models.notification import NotificationDispatchLog, UserNotificationSettings
from app.models.nutrition import (
    NutritionDailySummary,
    NutritionEntry,
    NutritionHealthCorrelation,
    UserNutritionGoal,
    WaterIntakeLog,
)
from app.models.store import Purchase, StoreCartItem, StoreOrder, WishlistItem
from app.models.user import User, UserApiKeys
from app.schemas.user import NotificationPreferencesSchema, SimpleMessageResponse, UserSettingsResponse

_BOOLEAN_PREFERENCES: dict[str, str] = {
    "dailyCheckInReminder": "daily_check_in_reminder",
    "weeklyReflection": "weekly_reflection",
    "communityReplies": "community_replies",
    "emailNotifications": "email_notifications",
    "pushNotifications": "push_notifications",
    "challengeUpdates": "challenge_updates",
    "aiRecommendations": "ai_recommendations",
}
_PROFILE_TEXT_FIELDS: tuple[tuple[str, str], ...] = (
    ("displayName", "display_name"),
    ("primaryGoal", "primary_goal"),
    ("experienceLevel", "experience_level"),
    ("activityLevel", "activity_level"),
    ("timeAvailability", "time_availability"),
)
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_CONFIRM_DELETE_TEXT = "DELETE MY ACCOUNT"


def _is_https_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme.lower() == "https" and bool(parsed.netloc)


def _is_string_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= 20
        and all(isinstance(item, str) and len(item.strip()) <= 50 for item in value)
    )


def _default_notifications() -> NotificationPreferencesSchema:
    return NotificationPreferencesSchema(
        daily_check_in_reminder=False,
        weekly_reflection=False,
        community_replies=False,
        email_notifications=True,
        push_notifications=False,
        challenge_updates=True,
        ai_recommendations=True,
    )


def _serialize_notification_settings(
    row: UserNotificationSettings | None,
) -> NotificationPreferencesSchema | None:
    if row is None:
        return None
    return NotificationPreferencesSchema(
        daily_check_in_reminder=row.daily_check_in_reminder,
        weekly_reflection=row.weekly_reflection,
        community_replies=row.community_replies,
        email_notifications=row.email_notifications,
        push_notifications=row.push_notifications,
        challenge_updates=row.challenge_updates,
        ai_recommendations=row.ai_recommendations,
    )


def _build_settings_response(
    user: User,
    notif_row: UserNotificationSettings | None,
    *,
    default_notifications_if_missing: bool,
) -> UserSettingsResponse:
    notif_schema = _serialize_notification_settings(notif_row)
    notifications = (
        notif_schema
        if notif_schema is not None
        else (_default_notifications() if default_notifications_if_missing else None)
    )
    return UserSettingsResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        age=user.age,
        primary_goal=user.primary_goal,
        experience_level=user.experience_level,
        activity_level=user.activity_level,
        time_availability=user.time_availability,
        dietary_preferences=user.dietary_preferences,
        wellness_interests=user.wellness_interests,
        share_health_data=user.share_health_data,
        personalized_recommendations=user.personalized_recommendations,
        notification_settings=notif_schema,
        notifications=notifications,
    )


def validate_settings_payload(raw: Any) -> tuple[dict[str, Any], dict[str, bool] | None]:
    """Validate and extract PATCH /user/settings updates mirroring Node validateSettingsBody."""
    if not isinstance(raw, dict):
        raise AppError(400, "Settings payload must be an object.")
    if "displayName" in raw:
        dn = raw["displayName"]
        if not isinstance(dn, str) or len(dn.strip()) < 1 or len(dn.strip()) > 80:
            raise AppError(400, "Name must be between 1 and 80 characters.")
    if "email" in raw:
        em = raw["email"]
        if not isinstance(em, str) or not _EMAIL_RE.match(em.strip()):
            raise AppError(400, "Enter a valid email address.")
    if "age" in raw and raw["age"] is not None:
        age = raw["age"]
        if type(age) is not int or age < 13 or age > 120:
            raise AppError(400, "Age must be between 13 and 120.")
    if "avatarUrl" in raw and raw["avatarUrl"] is not None:
        av = raw["avatarUrl"]
        if not isinstance(av, str) or not _is_https_url(av):
            raise AppError(400, "Profile photo must be a valid HTTPS image URL.")
    for camel_key, _ in _PROFILE_TEXT_FIELDS:
        if camel_key in raw and raw[camel_key] is not None:
            val = raw[camel_key]
            if not isinstance(val, str) or len(val.strip()) > 120:
                raise AppError(400, f"{camel_key} must be 120 characters or fewer.")
    if "dietaryPreferences" in raw and not _is_string_list(raw["dietaryPreferences"]):
        raise AppError(400, "Dietary preferences must be a list of up to 20 short values.")
    if "wellnessInterests" in raw and not _is_string_list(raw["wellnessInterests"]):
        raise AppError(400, "Wellness interests must be a list of up to 20 short values.")
    if "shareHealthData" in raw and type(raw["shareHealthData"]) is not bool:
        raise AppError(400, "shareHealthData must be a boolean.")
    if "personalizedRecommendations" in raw and type(raw["personalizedRecommendations"]) is not bool:
        raise AppError(400, "personalizedRecommendations must be a boolean.")

    notif_updates: dict[str, bool] | None = None
    if "notifications" in raw:
        notif_raw = raw["notifications"]
        if isinstance(notif_raw, list):
            raise AppError(400, "Notification preferences must be boolean values.")
        if not isinstance(notif_raw, dict):
            raise AppError(400, "notifications must be an object.")
        parsed_notif: dict[str, bool] = {}
        for k, v in notif_raw.items():
            if k not in _BOOLEAN_PREFERENCES or type(v) is not bool:
                raise AppError(400, "Notification preferences must be boolean values.")
            parsed_notif[k] = v
        notif_updates = parsed_notif

    profile_updates: dict[str, Any] = {}
    for camel_key, attr_name in _PROFILE_TEXT_FIELDS:
        if camel_key in raw:
            val = raw[camel_key]
            profile_updates[attr_name] = (val.strip() or None) if isinstance(val, str) else val
    if "email" in raw:
        profile_updates["email"] = raw["email"].strip().lower()
    if "age" in raw:
        profile_updates["age"] = raw["age"]
    if "avatarUrl" in raw:
        av_val = raw["avatarUrl"]
        profile_updates["avatar_url"] = (av_val.strip() or None) if isinstance(av_val, str) else None
    if "dietaryPreferences" in raw:
        profile_updates["dietary_preferences"] = [
            item.strip() for item in raw["dietaryPreferences"] if item.strip()
        ]
    if "wellnessInterests" in raw:
        profile_updates["wellness_interests"] = [
            item.strip() for item in raw["wellnessInterests"] if item.strip()
        ]
    if "shareHealthData" in raw:
        profile_updates["share_health_data"] = raw["shareHealthData"]
    if "personalizedRecommendations" in raw:
        profile_updates["personalized_recommendations"] = raw["personalizedRecommendations"]

    return profile_updates, notif_updates


def validate_password_change_payload(raw: Any) -> tuple[str, str]:
    """Validate POST /user/password payload mirroring Node validation."""
    if not isinstance(raw, dict):
        raise AppError(400, "Enter your current password and a new password of 8 to 128 characters.")
    current_pw = raw.get("currentPassword")
    new_pw = raw.get("newPassword")
    if (
        not isinstance(current_pw, str)
        or not isinstance(new_pw, str)
        or len(new_pw) < 8
        or len(new_pw) > 128
    ):
        raise AppError(400, "Enter your current password and a new password of 8 to 128 characters.")
    return current_pw, new_pw


async def get_user_settings(session: AsyncSession, user_id: uuid.UUID) -> UserSettingsResponse:
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise AppError(404, "User not found")
    notif = (
        await session.execute(
            select(UserNotificationSettings).where(UserNotificationSettings.user_id == user_id)
        )
    ).scalar_one_or_none()
    return _build_settings_response(user, notif, default_notifications_if_missing=True)


async def patch_user_settings(
    session: AsyncSession,
    user_id: uuid.UUID,
    raw_body: Any,
) -> UserSettingsResponse:
    profile_updates, notif_updates = validate_settings_payload(raw_body)
    now = timeutil.utc_now().replace(tzinfo=None)
    try:
        if profile_updates:
            await session.execute(
                update(User).where(User.id == user_id).values(**profile_updates, updated_at=now)
            )
        if notif_updates is not None:
            insert_values: dict[str, Any] = {
                "id": uuid.uuid4(),
                "user_id": user_id,
                "created_at": now,
                "updated_at": now,
            }
            update_values: dict[str, Any] = {"updatedAt": now}
            for camel_key, bool_val in notif_updates.items():
                attr_name = _BOOLEAN_PREFERENCES[camel_key]
                insert_values[attr_name] = bool_val
                update_values[camel_key] = bool_val
            stmt = pg_insert(UserNotificationSettings).values(**insert_values)
            stmt = stmt.on_conflict_do_update(
                index_elements=[UserNotificationSettings.user_id],
                set_=update_values,
            )
            await session.execute(stmt)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        pgcode = getattr(exc.orig, "pgcode", None) or getattr(exc.orig, "sqlstate", None)
        if pgcode == "23505" or "unique" in str(exc).lower():
            raise AppError(
                409,
                "That email address is already associated with another account.",
            ) from exc
        raise

    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise AppError(404, "User not found")
    notif = (
        await session.execute(
            select(UserNotificationSettings).where(UserNotificationSettings.user_id == user_id)
        )
    ).scalar_one_or_none()
    return _build_settings_response(user, notif, default_notifications_if_missing=False)


async def change_user_password(
    session: AsyncSession,
    user_id: uuid.UUID,
    raw_body: Any,
) -> SimpleMessageResponse:
    current_pw, new_pw = validate_password_change_payload(raw_body)
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise AppError(404, "User not found")
    if not user.password_hash:
        raise AppError(409, "Password changes are unavailable for this sign-in method.")
    if not verify_password(current_pw, user.password_hash):
        raise AppError(400, "Current password is incorrect.")
    now = timeutil.utc_now().replace(tzinfo=None)
    user.password_hash = hash_password(new_pw)
    user.updated_at = now
    await session.commit()
    return SimpleMessageResponse(message="Password updated successfully.")


async def delete_user_account(
    session: AsyncSession,
    user_id: uuid.UUID,
    raw_body: Any,
) -> SimpleMessageResponse:
    if not isinstance(raw_body, dict) or raw_body.get("confirmation") != _CONFIRM_DELETE_TEXT:
        raise AppError(400, "Type DELETE MY ACCOUNT to confirm account deletion.")

    now = timeutil.utc_now().replace(tzinfo=None)
    deleted_email = f"deleted+{user_id}@deleted.steadyai.invalid"
    deleted_username = f"deleted_{user_id}"

    await session.execute(delete(DailyWellnessCheckIn).where(DailyWellnessCheckIn.user_id == user_id))
    await session.execute(delete(HealthRecord).where(HealthRecord.user_id == user_id))
    await session.execute(delete(UserHealthConnection).where(UserHealthConnection.user_id == user_id))
    await session.execute(delete(NutritionEntry).where(NutritionEntry.user_id == user_id))
    await session.execute(delete(WaterIntakeLog).where(WaterIntakeLog.user_id == user_id))
    await session.execute(delete(UserNutritionGoal).where(UserNutritionGoal.user_id == user_id))
    await session.execute(delete(NutritionDailySummary).where(NutritionDailySummary.user_id == user_id))
    await session.execute(
        delete(NutritionHealthCorrelation).where(NutritionHealthCorrelation.user_id == user_id)
    )
    await session.execute(delete(UserApiKeys).where(UserApiKeys.user_id == user_id))
    await session.execute(delete(UserNotificationSettings).where(UserNotificationSettings.user_id == user_id))
    await session.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id == user_id))
    await session.execute(delete(StoreCartItem).where(StoreCartItem.user_id == user_id))
    await session.execute(delete(WishlistItem).where(WishlistItem.user_id == user_id))
    await session.execute(delete(AssistantConversation).where(AssistantConversation.user_id == user_id))

    await session.execute(
        update(Purchase)
        .where(Purchase.buyer_id == user_id)
        .values(
            customer_name=None,
            customer_email=None,
            delivery_address=None,
            delivery_city=None,
            delivery_postal_code=None,
            delivery_country=None,
            updated_at=now,
        )
    )
    await session.execute(
        update(StoreOrder)
        .where(StoreOrder.user_id == user_id)
        .values(
            customer_name="Deleted account",
            customer_email=deleted_email,
            customer_phone=None,
            shipping_address="",
            city="",
            state="",
            postal_code="",
            country="",
            updated_at=now,
        )
    )
    await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            email=deleted_email,
            username=deleted_username,
            display_name="Deleted account",
            avatar_url=None,
            age=None,
            primary_goal=None,
            experience_level=None,
            activity_level=None,
            time_availability=None,
            dietary_preferences=[],
            wellness_interests=[],
            bio=None,
            fitness_goals=[],
            nutrition_preferences=[],
            appearance_settings=null(),
            privacy_settings=null(),
            security_settings=null(),
            share_health_data=False,
            personalized_recommendations=False,
            password_hash=None,
            deactivated_at=now,
            updated_at=now,
        )
    )
    await session.commit()
    return SimpleMessageResponse(
        message="Your account has been deleted and personal wellness data removed."
    )
