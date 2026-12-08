from __future__ import annotations

import uuid

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from app.models.enums import (
    MealType,
    NutritionDataSource,
    NutritionEntryStatus,
    NutritionInputType,
    NutritionMealContext,
)
from app.schemas.common import CamelModel, JsDatetime, JsNumber


class NutritionItemInput(CamelModel):
    name: str
    quantity: float | None = None
    unit: str | None = None
    calories: float
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    fiber_g: float | None = None
    sodium_mg: float | None = None
    sugar_g: float | None = None
    saturated_fat_g: float | None = None
    confidence: float | None = None


class IngestNutritionRequest(CamelModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    input_type: str
    raw_text: str | None = None
    consumed_at: str | None = None
    items: list[NutritionItemInput] | None = None
    image_urls: list[str] | None = None


class IngestNutritionResponse(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    total_calories: int
    total_protein_g: JsNumber
    total_carbs_g: JsNumber
    total_fat_g: JsNumber
    status: NutritionEntryStatus
    item_count: int
    consumed_at: JsDatetime
    created_at: JsDatetime


class NutritionImageResponse(CamelModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    storage_url: str
    mime_type: str | None
    width: int | None
    height: int | None
    created_at: JsDatetime
    updated_at: JsDatetime


class TodayNutritionItemSchema(CamelModel):
    id: uuid.UUID
    name: str
    quantity: JsNumber | None
    unit: str | None
    calories: int
    protein_g: JsNumber | None
    carbs_g: JsNumber | None
    fat_g: JsNumber | None


class TodayNutritionEntrySchema(CamelModel):
    id: uuid.UUID
    raw_text: str | None
    input_type: NutritionInputType
    consumed_at: JsDatetime
    total_calories: int
    total_protein_g: JsNumber
    total_carbs_g: JsNumber
    total_fat_g: JsNumber
    items: list[TodayNutritionItemSchema]


class TodayNutritionResponse(CamelModel):
    total_calories: int
    target_calories: int
    protein_g: JsNumber
    target_protein_g: JsNumber
    carbs_g: JsNumber
    target_carbs_g: JsNumber
    fat_g: JsNumber
    target_fat_g: JsNumber
    water_ml: int
    target_water_ml: int
    entries: list[TodayNutritionEntrySchema]


class NutritionItemDetailSchema(CamelModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    name: str
    quantity: JsNumber | None
    unit: str | None
    calories: int
    protein_g: JsNumber | None
    carbs_g: JsNumber | None
    fat_g: JsNumber | None
    confidence: JsNumber | None
    fiber_g: JsNumber | None
    sodium_mg: JsNumber | None
    sugar_g: JsNumber | None
    saturated_fat_g: JsNumber | None
    cholesterol_mg: JsNumber | None
    potassium_mg: JsNumber | None
    vitamin_c_mg: JsNumber | None
    iron_mg: JsNumber | None
    calcium_mg: JsNumber | None
    glycemic_index: int | None
    created_at: JsDatetime
    updated_at: JsDatetime


class NutritionEntryDetailResponse(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    input_type: NutritionInputType
    raw_text: str | None
    consumed_at: JsDatetime
    status: NutritionEntryStatus
    total_calories: int | None
    total_protein_g: JsNumber | None
    total_carbs_g: JsNumber | None
    total_fat_g: JsNumber | None
    meal_type: MealType | None
    meal_context: NutritionMealContext | None
    data_source: NutritionDataSource
    notes: str | None
    created_at: JsDatetime
    updated_at: JsDatetime
    items: list[NutritionItemDetailSchema]


class NutritionGoalDefaultResponse(CamelModel):
    daily_calorie_target: int
    daily_protein_g: JsNumber | None
    daily_carbs_g: JsNumber | None
    daily_fat_g: JsNumber | None
    daily_fiber_g: JsNumber | None
    daily_water_ml: int


class NutritionGoalResponse(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    daily_calorie_target: int
    daily_protein_g: JsNumber | None
    daily_carbs_g: JsNumber | None
    daily_fat_g: JsNumber | None
    daily_fiber_g: JsNumber | None
    daily_water_ml: int
    daily_sugar_g: JsNumber | None
    daily_sodium_mg: JsNumber | None
    daily_cholesterol_mg: JsNumber | None
    tracking_mode: str
    created_at: JsDatetime
    updated_at: JsDatetime


class UpsertNutritionGoalRequest(CamelModel):
    daily_calorie_target: int | None = None
    daily_protein_g: float | None = None
    daily_carbs_g: float | None = None
    daily_fat_g: float | None = None
    daily_fiber_g: float | None = None
    daily_water_ml: int | None = None
    daily_sugar_g: float | None = None
    daily_sodium_mg: float | None = None
    daily_cholesterol_mg: float | None = None
    tracking_mode: str | None = None
