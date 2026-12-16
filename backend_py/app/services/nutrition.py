from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import timeutil
from app.core.config import Settings
from app.core.errors import AppError
from app.core.timeutil import utc_day_start
from app.models.base import utcnow
from app.models.enums import NutritionDataSource, NutritionEntryStatus, NutritionInputType
from app.models.nutrition import (
    NutritionAiAnalysis,
    NutritionDailySummary,
    NutritionEntry,
    NutritionImage,
    NutritionItem,
    UserNutritionGoal,
    WaterIntakeLog,
)
from app.schemas.nutrition import (
    IngestNutritionRequest,
    IngestNutritionResponse,
    NutritionEntryDetailResponse,
    NutritionGoalDefaultResponse,
    NutritionGoalResponse,
    NutritionImageResponse,
    NutritionItemDetailSchema,
    TodayNutritionEntrySchema,
    TodayNutritionItemSchema,
    TodayNutritionResponse,
    UpsertNutritionGoalRequest,
)
from app.services.nutrition_ai import (
    EstimatedNutritionItem,
    NutritionEstimationResult,
    estimate_nutrition,
    validate_allowed_image_urls,
)
from app.services.supabase_storage import upload_nutrition_image

ALLOWED_INPUT_TYPES = frozenset(
    {
        NutritionInputType.TEXT.value,
        NutritionInputType.IMAGE.value,
        NutritionInputType.TEXT_AND_IMAGE.value,
    }
)
MAX_UPLOAD_IMAGE_BYTES = 10 * 1024 * 1024


def _parse_consumed_at(raw_consumed_at: str | None) -> datetime:
    if raw_consumed_at is None or not raw_consumed_at.strip():
        return timeutil.utc_now()
    try:
        parsed = datetime.fromisoformat(raw_consumed_at.strip())
    except ValueError as exc:
        raise AppError(400, "Invalid consumedAt date format") from exc
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _to_decimal(val: float | Decimal | None) -> Decimal | None:
    if val is None:
        return None
    return Decimal(str(val))


def _number_or_zero(val: Decimal | float | None) -> int | float:
    if val is None:
        return 0
    fval = float(val)
    return int(fval) if fval.is_integer() else fval


def _round_1(val: float) -> Decimal:
    return Decimal(str(round(val, 2)))


async def ingest_nutrition_entry(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: IngestNutritionRequest,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> IngestNutritionResponse:
    """Ingest a meal via manual items or AI/heuristic estimation inside one DB transaction."""
    if payload.input_type not in ALLOWED_INPUT_TYPES:
        raise AppError(400, "Invalid inputType")

    consumed_at = _parse_consumed_at(payload.consumed_at)
    image_targets = validate_allowed_image_urls(payload.image_urls, settings)

    items: list[EstimatedNutritionItem]
    estimation_meta: NutritionEstimationResult | None = None

    if payload.items and len(payload.items) > 0:
        items = [
            EstimatedNutritionItem(
                name=item.name.strip() or "Meal item",
                quantity=item.quantity,
                unit=item.unit,
                calories=max(0, round(item.calories)),
                protein_g=item.protein_g,
                carbs_g=item.carbs_g,
                fat_g=item.fat_g,
                fiber_g=item.fiber_g,
                sodium_mg=item.sodium_mg,
                sugar_g=item.sugar_g,
                saturated_fat_g=item.saturated_fat_g,
                confidence=item.confidence,
            )
            for item in payload.items
        ]
    else:
        raw_text_trimmed = payload.raw_text.strip() if payload.raw_text else ""
        if not raw_text_trimmed and not image_targets:
            raise AppError(400, "Provide items, rawText, or imageUrls")
        if http_client is not None:
            estimation_meta = await estimate_nutrition(
                payload.raw_text or "",
                image_targets,
                settings=settings,
                http_client=http_client,
            )
        else:
            async with httpx.AsyncClient(timeout=None) as temp_client:
                estimation_meta = await estimate_nutrition(
                    payload.raw_text or "",
                    image_targets,
                    settings=settings,
                    http_client=temp_client,
                )
        items = estimation_meta.items

    total_calories = sum(item.calories for item in items)
    total_protein_f = sum(item.protein_g or 0.0 for item in items)
    total_carbs_f = sum(item.carbs_g or 0.0 for item in items)
    total_fat_f = sum(item.fat_g or 0.0 for item in items)

    now = utcnow()
    data_source = (
        NutritionDataSource.MANUAL
        if estimation_meta is None
        else (
            NutritionDataSource.AI_IMAGE
            if payload.input_type in {NutritionInputType.IMAGE.value, NutritionInputType.TEXT_AND_IMAGE.value}
            else NutritionDataSource.AI_TEXT
        )
    )

    entry = NutritionEntry(
        user_id=user_id,
        input_type=NutritionInputType(payload.input_type),
        raw_text=payload.raw_text,
        consumed_at=consumed_at,
        status=NutritionEntryStatus.PROCESSED,
        total_calories=total_calories,
        total_protein_g=_round_1(total_protein_f),
        total_carbs_g=_round_1(total_carbs_f),
        total_fat_g=_round_1(total_fat_f),
        data_source=data_source,
        created_at=now,
        updated_at=now,
    )
    session.add(entry)
    await session.flush()

    for target in image_targets:
        session.add(
            NutritionImage(
                entry_id=entry.id,
                storage_url=target.url,
                created_at=now,
                updated_at=now,
            )
        )

    for item in items:
        session.add(
            NutritionItem(
                entry_id=entry.id,
                name=item.name,
                quantity=_to_decimal(item.quantity),
                unit=item.unit,
                calories=item.calories,
                protein_g=_to_decimal(item.protein_g),
                carbs_g=_to_decimal(item.carbs_g),
                fat_g=_to_decimal(item.fat_g),
                fiber_g=_to_decimal(item.fiber_g),
                sodium_mg=_to_decimal(item.sodium_mg),
                sugar_g=_to_decimal(item.sugar_g),
                saturated_fat_g=_to_decimal(item.saturated_fat_g),
                confidence=_to_decimal(item.confidence),
                created_at=now,
                updated_at=now,
            )
        )

    raw_response: dict[str, Any] = (
        estimation_meta.raw_response
        if estimation_meta is not None
        else {"source": "manual-input", "itemCount": len(items)}
    )
    session.add(
        NutritionAiAnalysis(
            entry_id=entry.id,
            model_name=estimation_meta.model_name if estimation_meta is not None else "manual-input",
            prompt_version=estimation_meta.prompt_version if estimation_meta is not None else "manual-input-v1",
            status=NutritionEntryStatus.PROCESSED,
            confidence=_to_decimal(estimation_meta.confidence if estimation_meta is not None else 1.0),
            raw_response=raw_response,
            created_at=now,
            updated_at=now,
        )
    )

    summary_date = consumed_at.astimezone(UTC).date()
    summary_stmt = (
        pg_insert(NutritionDailySummary)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            date=summary_date,
            total_calories=total_calories,
            total_protein_g=_round_1(total_protein_f),
            total_carbs_g=_round_1(total_carbs_f),
            total_fat_g=_round_1(total_fat_f),
            entry_count=1,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[NutritionDailySummary.user_id, NutritionDailySummary.date],
            set_={
                "totalCalories": NutritionDailySummary.total_calories + total_calories,
                "totalProteinG": NutritionDailySummary.total_protein_g + _round_1(total_protein_f),
                "totalCarbsG": NutritionDailySummary.total_carbs_g + _round_1(total_carbs_f),
                "totalFatG": NutritionDailySummary.total_fat_g + _round_1(total_fat_f),
                "entryCount": NutritionDailySummary.entry_count + 1,
                "updatedAt": now,
            },
        )
    )
    await session.execute(summary_stmt)
    await session.commit()

    return IngestNutritionResponse(
        id=entry.id,
        user_id=entry.user_id,
        total_calories=total_calories,
        total_protein_g=_round_1(total_protein_f),
        total_carbs_g=_round_1(total_carbs_f),
        total_fat_g=_round_1(total_fat_f),
        status=entry.status,
        item_count=len(items),
        consumed_at=entry.consumed_at,
        created_at=entry.created_at,
    )


async def add_nutrition_image_to_entry(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    entry_id: str,
    content: bytes,
    mime_type: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> NutritionImageResponse:
    """Validate ownership, upload meal image to Supabase Storage, and record NutritionImage."""
    clean_mime = mime_type.split(";", 1)[0].strip().lower()
    if not clean_mime.startswith("image/"):
        raise AppError(400, "Only image uploads are allowed")
    if not content:
        raise AppError(400, "Image file is required")
    if len(content) > MAX_UPLOAD_IMAGE_BYTES:
        raise AppError(400, "Image exceeds maximum allowed size of 10 MB")

    try:
        entry_uuid = uuid.UUID(entry_id)
    except ValueError as exc:
        raise AppError(404, "Nutrition entry not found") from exc

    existing = await session.scalar(
        select(NutritionEntry.id).where(
            NutritionEntry.id == entry_uuid,
            NutritionEntry.user_id == user_id,
        )
    )
    if existing is None:
        raise AppError(404, "Nutrition entry not found")

    if http_client is not None:
        uploaded = await upload_nutrition_image(
            user_id=user_id,
            entry_id=entry_uuid,
            content=content,
            mime_type=clean_mime,
            settings=settings,
            http_client=http_client,
        )
    else:
        async with httpx.AsyncClient(timeout=None) as temp_client:
            uploaded = await upload_nutrition_image(
                user_id=user_id,
                entry_id=entry_uuid,
                content=content,
                mime_type=clean_mime,
                settings=settings,
                http_client=temp_client,
            )

    now = utcnow()
    image_row = NutritionImage(
        entry_id=entry_uuid,
        storage_url=uploaded.storage_url,
        mime_type=uploaded.mime_type,
        created_at=now,
        updated_at=now,
    )
    session.add(image_row)
    await session.commit()

    return NutritionImageResponse(
        id=image_row.id,
        entry_id=image_row.entry_id,
        storage_url=image_row.storage_url,
        mime_type=image_row.mime_type,
        width=image_row.width,
        height=image_row.height,
        created_at=image_row.created_at,
        updated_at=image_row.updated_at,
    )


async def get_today_nutrition(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> TodayNutritionResponse:
    """Fetch today's UTC nutrition summary, targets (2000/160/220/70/2000 Q6 defaults), water, and entries."""
    day_start = utc_day_start()
    day_end = day_start + timedelta(days=1)

    entries = list(
        (
            await session.scalars(
                select(NutritionEntry)
                .where(
                    NutritionEntry.user_id == user_id,
                    NutritionEntry.consumed_at >= day_start,
                    NutritionEntry.consumed_at < day_end,
                )
                .options(selectinload(NutritionEntry.items))
                .order_by(NutritionEntry.consumed_at.desc())
            )
        ).all()
    )

    goal = await session.scalar(select(UserNutritionGoal).where(UserNutritionGoal.user_id == user_id).limit(1))

    water_sum = await session.scalar(
        select(func.coalesce(func.sum(WaterIntakeLog.amount_ml), 0)).where(
            WaterIntakeLog.user_id == user_id,
            WaterIntakeLog.logged_at >= day_start,
            WaterIntakeLog.logged_at < day_end,
        )
    )

    total_calories = sum(int(e.total_calories or 0) for e in entries)
    protein_g = sum(float(e.total_protein_g or 0) for e in entries)
    carbs_g = sum(float(e.total_carbs_g or 0) for e in entries)
    fat_g = sum(float(e.total_fat_g or 0) for e in entries)

    target_calories = goal.daily_calorie_target if goal is not None else 2000
    target_protein = _number_or_zero(goal.daily_protein_g) if goal is not None and goal.daily_protein_g is not None else 160
    target_carbs = _number_or_zero(goal.daily_carbs_g) if goal is not None and goal.daily_carbs_g is not None else 220
    target_fat = _number_or_zero(goal.daily_fat_g) if goal is not None and goal.daily_fat_g is not None else 70
    target_water = goal.daily_water_ml if goal is not None else 2000

    mapped_entries = [
        TodayNutritionEntrySchema(
            id=entry.id,
            raw_text=entry.raw_text,
            input_type=entry.input_type,
            consumed_at=entry.consumed_at,
            total_calories=int(entry.total_calories or 0),
            total_protein_g=entry.total_protein_g or Decimal(0),
            total_carbs_g=entry.total_carbs_g or Decimal(0),
            total_fat_g=entry.total_fat_g or Decimal(0),
            items=[
                TodayNutritionItemSchema(
                    id=item.id,
                    name=item.name,
                    quantity=item.quantity,
                    unit=item.unit,
                    calories=item.calories,
                    protein_g=item.protein_g,
                    carbs_g=item.carbs_g,
                    fat_g=item.fat_g,
                )
                for item in entry.items
            ],
        )
        for entry in entries
    ]

    return TodayNutritionResponse(
        total_calories=total_calories,
        target_calories=target_calories,
        protein_g=protein_g,
        target_protein_g=target_protein,
        carbs_g=carbs_g,
        target_carbs_g=target_carbs,
        fat_g=fat_g,
        target_fat_g=target_fat,
        water_ml=int(water_sum or 0),
        target_water_ml=target_water,
        entries=mapped_entries,
    )


async def list_recent_nutrition_entries(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    limit: int = 10,
) -> list[NutritionEntryDetailResponse]:
    """List recent nutrition entries with their items."""
    clamped_limit = min(max(limit, 1), 100)
    entries = list(
        (
            await session.scalars(
                select(NutritionEntry)
                .where(NutritionEntry.user_id == user_id)
                .options(selectinload(NutritionEntry.items))
                .order_by(NutritionEntry.consumed_at.desc())
                .limit(clamped_limit)
            )
        ).all()
    )

    return [
        NutritionEntryDetailResponse(
            id=entry.id,
            user_id=entry.user_id,
            input_type=entry.input_type,
            raw_text=entry.raw_text,
            consumed_at=entry.consumed_at,
            status=entry.status,
            total_calories=entry.total_calories,
            total_protein_g=entry.total_protein_g,
            total_carbs_g=entry.total_carbs_g,
            total_fat_g=entry.total_fat_g,
            meal_type=entry.meal_type,
            meal_context=entry.meal_context,
            data_source=entry.data_source,
            notes=entry.notes,
            created_at=entry.created_at,
            updated_at=entry.updated_at,
            items=[
                NutritionItemDetailSchema(
                    id=item.id,
                    entry_id=item.entry_id,
                    name=item.name,
                    quantity=item.quantity,
                    unit=item.unit,
                    calories=item.calories,
                    protein_g=item.protein_g,
                    carbs_g=item.carbs_g,
                    fat_g=item.fat_g,
                    confidence=item.confidence,
                    fiber_g=item.fiber_g,
                    sodium_mg=item.sodium_mg,
                    sugar_g=item.sugar_g,
                    saturated_fat_g=item.saturated_fat_g,
                    cholesterol_mg=item.cholesterol_mg,
                    potassium_mg=item.potassium_mg,
                    vitamin_c_mg=item.vitamin_c_mg,
                    iron_mg=item.iron_mg,
                    calcium_mg=item.calcium_mg,
                    glycemic_index=item.glycemic_index,
                    created_at=item.created_at,
                    updated_at=item.updated_at,
                )
                for item in entry.items
            ],
        )
        for entry in entries
    ]


def _to_goal_response(goal: UserNutritionGoal) -> NutritionGoalResponse:
    return NutritionGoalResponse(
        id=goal.id,
        user_id=goal.user_id,
        daily_calorie_target=goal.daily_calorie_target,
        daily_protein_g=goal.daily_protein_g,
        daily_carbs_g=goal.daily_carbs_g,
        daily_fat_g=goal.daily_fat_g,
        daily_fiber_g=goal.daily_fiber_g,
        daily_water_ml=goal.daily_water_ml,
        daily_sugar_g=goal.daily_sugar_g,
        daily_sodium_mg=goal.daily_sodium_mg,
        daily_cholesterol_mg=goal.daily_cholesterol_mg,
        tracking_mode=goal.tracking_mode,
        created_at=goal.created_at,
        updated_at=goal.updated_at,
    )


async def get_nutrition_goals(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> NutritionGoalResponse | NutritionGoalDefaultResponse:
    """Get user nutrition goal or default target structure."""
    goal = await session.scalar(select(UserNutritionGoal).where(UserNutritionGoal.user_id == user_id).limit(1))
    if goal is None:
        return NutritionGoalDefaultResponse(
            daily_calorie_target=2000,
            daily_protein_g=None,
            daily_carbs_g=None,
            daily_fat_g=None,
            daily_fiber_g=None,
            daily_water_ml=2000,
        )
    return _to_goal_response(goal)


async def upsert_nutrition_goals(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: UpsertNutritionGoalRequest,
) -> NutritionGoalResponse:
    """Create or update user nutrition goals cleanly."""
    now = utcnow()
    existing = await session.scalar(select(UserNutritionGoal).where(UserNutritionGoal.user_id == user_id).limit(1))
    if existing is None:
        goal = UserNutritionGoal(
            user_id=user_id,
            daily_calorie_target=payload.daily_calorie_target if payload.daily_calorie_target is not None else 2000,
            daily_protein_g=_to_decimal(payload.daily_protein_g),
            daily_carbs_g=_to_decimal(payload.daily_carbs_g),
            daily_fat_g=_to_decimal(payload.daily_fat_g),
            daily_fiber_g=_to_decimal(payload.daily_fiber_g),
            daily_water_ml=payload.daily_water_ml if payload.daily_water_ml is not None else 2000,
            daily_sugar_g=_to_decimal(payload.daily_sugar_g),
            daily_sodium_mg=_to_decimal(payload.daily_sodium_mg),
            daily_cholesterol_mg=_to_decimal(payload.daily_cholesterol_mg),
            tracking_mode=payload.tracking_mode or "basic",
            created_at=now,
            updated_at=now,
        )
        session.add(goal)
        await session.commit()
        return _to_goal_response(goal)

    if payload.daily_calorie_target is not None:
        existing.daily_calorie_target = payload.daily_calorie_target
    if payload.daily_protein_g is not None:
        existing.daily_protein_g = _to_decimal(payload.daily_protein_g)
    if payload.daily_carbs_g is not None:
        existing.daily_carbs_g = _to_decimal(payload.daily_carbs_g)
    if payload.daily_fat_g is not None:
        existing.daily_fat_g = _to_decimal(payload.daily_fat_g)
    if payload.daily_fiber_g is not None:
        existing.daily_fiber_g = _to_decimal(payload.daily_fiber_g)
    if payload.daily_water_ml is not None:
        existing.daily_water_ml = payload.daily_water_ml
    if payload.daily_sugar_g is not None:
        existing.daily_sugar_g = _to_decimal(payload.daily_sugar_g)
    if payload.daily_sodium_mg is not None:
        existing.daily_sodium_mg = _to_decimal(payload.daily_sodium_mg)
    if payload.daily_cholesterol_mg is not None:
        existing.daily_cholesterol_mg = _to_decimal(payload.daily_cholesterol_mg)
    if payload.tracking_mode is not None:
        existing.tracking_mode = payload.tracking_mode
    existing.updated_at = now

    await session.commit()
    return _to_goal_response(existing)
