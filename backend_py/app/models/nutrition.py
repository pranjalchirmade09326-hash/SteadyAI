from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, Numeric, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import (
    MealTemplateSource,
    MealType,
    NutritionDataSource,
    NutritionEntryStatus,
    NutritionInputType,
    NutritionMealContext,
    pg_enum,
)
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.user import User


class NutritionEntry(Base):
    __tablename__ = "NutritionEntry"
    __table_args__ = (
        Index("NutritionEntry_userId_consumedAt_idx", "userId", "consumedAt"),
        Index("NutritionEntry_status_idx", "status"),
        Index("NutritionEntry_userId_mealType_idx", "userId", "mealType"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    input_type: Mapped[NutritionInputType] = mapped_column(
        "inputType",
        pg_enum(NutritionInputType, "NutritionInputType"),
        nullable=False,
    )
    raw_text: Mapped[str | None] = mapped_column("rawText", Text, nullable=True)
    consumed_at: Mapped[dt.datetime] = mapped_column("consumedAt", UtcNaive(), nullable=False)
    status: Mapped[NutritionEntryStatus] = mapped_column(
        "status",
        pg_enum(NutritionEntryStatus, "NutritionEntryStatus"),
        nullable=False,
        default=NutritionEntryStatus.PENDING,
        server_default=text("'PENDING'::\"NutritionEntryStatus\""),
    )
    total_calories: Mapped[int | None] = mapped_column("totalCalories", Integer, nullable=True)
    total_protein_g: Mapped[Decimal | None] = mapped_column("totalProteinG", Numeric(8, 2), nullable=True)
    total_carbs_g: Mapped[Decimal | None] = mapped_column("totalCarbsG", Numeric(8, 2), nullable=True)
    total_fat_g: Mapped[Decimal | None] = mapped_column("totalFatG", Numeric(8, 2), nullable=True)
    meal_type: Mapped[MealType | None] = mapped_column("mealType", pg_enum(MealType, "MealType"), nullable=True)
    meal_context: Mapped[NutritionMealContext | None] = mapped_column(
        "mealContext",
        pg_enum(NutritionMealContext, "NutritionMealContext"),
        nullable=True,
    )
    data_source: Mapped[NutritionDataSource] = mapped_column(
        "dataSource",
        pg_enum(NutritionDataSource, "NutritionDataSource"),
        nullable=False,
        default=NutritionDataSource.AI_TEXT,
        server_default=text("'AI_TEXT'::\"NutritionDataSource\""),
    )
    notes: Mapped[str | None] = mapped_column("notes", Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="nutrition_entries")
    images: Mapped[list[NutritionImage]] = relationship(back_populates="entry", passive_deletes=True)
    items: Mapped[list[NutritionItem]] = relationship(back_populates="entry", passive_deletes=True)
    analyses: Mapped[list[NutritionAiAnalysis]] = relationship(back_populates="entry", passive_deletes=True)


class NutritionImage(Base):
    __tablename__ = "NutritionImage"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        "entryId",
        Uuid(as_uuid=True),
        ForeignKey("NutritionEntry.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    storage_url: Mapped[str] = mapped_column("storageUrl", Text, nullable=False)
    mime_type: Mapped[str | None] = mapped_column("mimeType", Text, nullable=True)
    width: Mapped[int | None] = mapped_column("width", Integer, nullable=True)
    height: Mapped[int | None] = mapped_column("height", Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    entry: Mapped[NutritionEntry] = relationship(back_populates="images")


class NutritionItem(Base):
    __tablename__ = "NutritionItem"
    __table_args__ = (Index("NutritionItem_entryId_idx", "entryId"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        "entryId",
        Uuid(as_uuid=True),
        ForeignKey("NutritionEntry.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column("name", Text, nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column("quantity", Numeric(10, 2), nullable=True)
    unit: Mapped[str | None] = mapped_column("unit", Text, nullable=True)
    calories: Mapped[int] = mapped_column("calories", Integer, nullable=False)
    protein_g: Mapped[Decimal | None] = mapped_column("proteinG", Numeric(8, 2), nullable=True)
    carbs_g: Mapped[Decimal | None] = mapped_column("carbsG", Numeric(8, 2), nullable=True)
    fat_g: Mapped[Decimal | None] = mapped_column("fatG", Numeric(8, 2), nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column("confidence", Numeric(5, 4), nullable=True)
    fiber_g: Mapped[Decimal | None] = mapped_column("fiberG", Numeric(8, 2), nullable=True)
    sodium_mg: Mapped[Decimal | None] = mapped_column("sodiumMg", Numeric(10, 2), nullable=True)
    sugar_g: Mapped[Decimal | None] = mapped_column("sugarG", Numeric(8, 2), nullable=True)
    saturated_fat_g: Mapped[Decimal | None] = mapped_column("saturatedFatG", Numeric(8, 2), nullable=True)
    cholesterol_mg: Mapped[Decimal | None] = mapped_column("cholesterolMg", Numeric(10, 2), nullable=True)
    potassium_mg: Mapped[Decimal | None] = mapped_column("potassiumMg", Numeric(10, 2), nullable=True)
    vitamin_c_mg: Mapped[Decimal | None] = mapped_column("vitaminCMg", Numeric(8, 2), nullable=True)
    iron_mg: Mapped[Decimal | None] = mapped_column("ironMg", Numeric(8, 2), nullable=True)
    calcium_mg: Mapped[Decimal | None] = mapped_column("calciumMg", Numeric(10, 2), nullable=True)
    glycemic_index: Mapped[int | None] = mapped_column("glycemicIndex", Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    entry: Mapped[NutritionEntry] = relationship(back_populates="items")


class NutritionAiAnalysis(Base):
    __tablename__ = "NutritionAiAnalysis"
    __table_args__ = (Index("NutritionAiAnalysis_entryId_createdAt_idx", "entryId", "createdAt"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        "entryId",
        Uuid(as_uuid=True),
        ForeignKey("NutritionEntry.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column("modelName", Text, nullable=False)
    model_version: Mapped[str | None] = mapped_column("modelVersion", Text, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column("promptVersion", Text, nullable=True)
    status: Mapped[NutritionEntryStatus] = mapped_column(
        "status",
        pg_enum(NutritionEntryStatus, "NutritionEntryStatus"),
        nullable=False,
        default=NutritionEntryStatus.PROCESSED,
        server_default=text("'PROCESSED'::\"NutritionEntryStatus\""),
    )
    confidence: Mapped[Decimal | None] = mapped_column("confidence", Numeric(5, 4), nullable=True)
    raw_response: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("rawResponse", JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column("errorMessage", Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    entry: Mapped[NutritionEntry] = relationship(back_populates="analyses")


class MealTemplate(Base):
    __tablename__ = "MealTemplate"
    __table_args__ = (
        Index("MealTemplate_slug_key", "slug", unique=True),
        Index("MealTemplate_mealType_isActive_idx", "mealType", "isActive"),
        Index("MealTemplate_calories_idx", "calories"),
        Index("MealTemplate_proteinG_idx", "proteinG"),
        Index("MealTemplate_isActive_source_idx", "isActive", "source"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column("slug", Text, nullable=False)
    name: Mapped[str] = mapped_column("name", Text, nullable=False)
    description: Mapped[str | None] = mapped_column("description", Text, nullable=True)
    meal_type: Mapped[MealType] = mapped_column("mealType", pg_enum(MealType, "MealType"), nullable=False)
    calories: Mapped[int] = mapped_column("calories", Integer, nullable=False)
    protein_g: Mapped[Decimal | None] = mapped_column("proteinG", Numeric(8, 2), nullable=True)
    carbs_g: Mapped[Decimal | None] = mapped_column("carbsG", Numeric(8, 2), nullable=True)
    fat_g: Mapped[Decimal | None] = mapped_column("fatG", Numeric(8, 2), nullable=True)
    fiber_g: Mapped[Decimal | None] = mapped_column("fiberG", Numeric(8, 2), nullable=True)
    prep_time_min: Mapped[int] = mapped_column("prepTimeMin", Integer, nullable=False)
    servings: Mapped[int] = mapped_column(
        "servings",
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    goal_tags: Mapped[list[str] | None] = mapped_column("goalTags", ARRAY(Text), nullable=True)
    diet_tags: Mapped[list[str] | None] = mapped_column("dietTags", ARRAY(Text), nullable=True)
    cuisine_tags: Mapped[list[str] | None] = mapped_column("cuisineTags", ARRAY(Text), nullable=True)
    ingredients: Mapped[dict[str, Any] | list[Any]] = mapped_column("ingredients", JSONB, nullable=False)
    steps: Mapped[dict[str, Any] | list[Any]] = mapped_column("steps", JSONB, nullable=False)
    image_url: Mapped[str | None] = mapped_column("imageUrl", Text, nullable=True)
    youtube_search_query: Mapped[str | None] = mapped_column("youtubeSearchQuery", Text, nullable=True)
    video_urls: Mapped[list[str] | None] = mapped_column(
        "videoUrls",
        ARRAY(Text),
        nullable=True,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    source: Mapped[MealTemplateSource] = mapped_column(
        "source",
        pg_enum(MealTemplateSource, "MealTemplateSource"),
        nullable=False,
        default=MealTemplateSource.CURATED,
        server_default=text("'CURATED'::\"MealTemplateSource\""),
    )
    is_active: Mapped[bool] = mapped_column(
        "isActive",
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class UserNutritionGoal(Base):
    __tablename__ = "UserNutritionGoal"
    __table_args__ = (Index("UserNutritionGoal_userId_key", "userId", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    daily_calorie_target: Mapped[int] = mapped_column(
        "dailyCalorieTarget",
        Integer,
        nullable=False,
        default=2000,
        server_default=text("2000"),
    )
    daily_protein_g: Mapped[Decimal | None] = mapped_column("dailyProteinG", Numeric(8, 2), nullable=True)
    daily_carbs_g: Mapped[Decimal | None] = mapped_column("dailyCarbsG", Numeric(8, 2), nullable=True)
    daily_fat_g: Mapped[Decimal | None] = mapped_column("dailyFatG", Numeric(8, 2), nullable=True)
    daily_fiber_g: Mapped[Decimal | None] = mapped_column("dailyFiberG", Numeric(8, 2), nullable=True)
    daily_water_ml: Mapped[int] = mapped_column(
        "dailyWaterMl",
        Integer,
        nullable=False,
        default=2000,
        server_default=text("2000"),
    )
    daily_sugar_g: Mapped[Decimal | None] = mapped_column("dailySugarG", Numeric(8, 2), nullable=True)
    daily_sodium_mg: Mapped[Decimal | None] = mapped_column("dailySodiumMg", Numeric(10, 2), nullable=True)
    daily_cholesterol_mg: Mapped[Decimal | None] = mapped_column("dailyCholesterolMg", Numeric(10, 2), nullable=True)
    tracking_mode: Mapped[str] = mapped_column(
        "trackingMode",
        Text,
        nullable=False,
        default="basic",
        server_default=text("'basic'::text"),
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="nutrition_goal")


class NutritionDailySummary(Base):
    __tablename__ = "NutritionDailySummary"
    __table_args__ = (
        Index("NutritionDailySummary_userId_date_idx", "userId", "date"),
        Index("NutritionDailySummary_userId_date_key", "userId", "date", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    date: Mapped[dt.date] = mapped_column("date", Date, nullable=False)
    total_calories: Mapped[int] = mapped_column(
        "totalCalories",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    total_protein_g: Mapped[Decimal] = mapped_column(
        "totalProteinG",
        Numeric(8, 2),
        nullable=False,
        default=Decimal(0),
        server_default=text("0"),
    )
    total_carbs_g: Mapped[Decimal] = mapped_column(
        "totalCarbsG",
        Numeric(8, 2),
        nullable=False,
        default=Decimal(0),
        server_default=text("0"),
    )
    total_fat_g: Mapped[Decimal] = mapped_column(
        "totalFatG",
        Numeric(8, 2),
        nullable=False,
        default=Decimal(0),
        server_default=text("0"),
    )
    total_fiber_g: Mapped[Decimal | None] = mapped_column("totalFiberG", Numeric(8, 2), nullable=True)
    total_sodium_mg: Mapped[Decimal | None] = mapped_column("totalSodiumMg", Numeric(10, 2), nullable=True)
    total_sugar_g: Mapped[Decimal | None] = mapped_column("totalSugarG", Numeric(8, 2), nullable=True)
    water_ml: Mapped[int] = mapped_column(
        "waterMl",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    entry_count: Mapped[int] = mapped_column(
        "entryCount",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    calorie_goal: Mapped[int | None] = mapped_column("calorieGoal", Integer, nullable=True)
    protein_goal_g: Mapped[Decimal | None] = mapped_column("proteinGoalG", Numeric(8, 2), nullable=True)
    goal_met_at: Mapped[dt.datetime | None] = mapped_column("goalMetAt", UtcNaive(), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="nutrition_daily_summaries")


class NutritionHealthCorrelation(Base):
    __tablename__ = "NutritionHealthCorrelation"
    __table_args__ = (
        Index("NutritionHealthCorrelation_userId_nutritionDate_idx", "userId", "nutritionDate"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    nutrition_date: Mapped[dt.date] = mapped_column("nutritionDate", Date, nullable=False)
    health_record_id: Mapped[uuid.UUID | None] = mapped_column("healthRecordId", Uuid(as_uuid=True), nullable=True)
    activity_type: Mapped[str | None] = mapped_column("activityType", Text, nullable=True)
    calories_burned: Mapped[int | None] = mapped_column("caloriesBurned", Integer, nullable=True)
    net_calories: Mapped[int | None] = mapped_column("netCalories", Integer, nullable=True)
    protein_adequacy: Mapped[Decimal | None] = mapped_column("proteinAdequacy", Numeric(5, 2), nullable=True)
    hydration_score: Mapped[Decimal | None] = mapped_column("hydrationScore", Numeric(5, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column("notes", Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="nutrition_health_correlations")


class WaterIntakeLog(Base):
    __tablename__ = "WaterIntakeLog"
    __table_args__ = (Index("WaterIntakeLog_userId_loggedAt_idx", "userId", "loggedAt"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    amount_ml: Mapped[int] = mapped_column("amountMl", Integer, nullable=False)
    logged_at: Mapped[dt.datetime] = mapped_column(
        "loggedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="water_intake_logs")
