from __future__ import annotations

import uuid

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from app.schemas.common import CamelModel, JsDatetime


class HealthRecordTypeSchema(CamelModel):
    type: str
    description: str
    unit: str


class HealthRecordTypesResponse(CamelModel):
    record_types: list[HealthRecordTypeSchema]


class ConnectSummaryRequest(CamelModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    user_id: str | None = None
    date: str
    steps: float
    activity_minutes: float
    source_app: str | None = None
    device_install_id: str | None = None


class ConnectSummaryMetricsSchema(CamelModel):
    steps: int
    activity_minutes: int


class ConnectSummaryResponse(CamelModel):
    connection_id: uuid.UUID
    sync_batch_id: uuid.UUID
    date: str
    records_upserted: int
    summary: ConnectSummaryMetricsSchema


class DailyMetricPointSchema(CamelModel):
    date: JsDatetime
    value: int | float


class StepsSummarySchema(CamelModel):
    total: int
    daily: list[DailyMetricPointSchema]


class ActivityMinutesSummarySchema(CamelModel):
    total: int
    entries: int


class ActiveZoneMinutesSummarySchema(CamelModel):
    total: int | None
    daily: list[DailyMetricPointSchema]


class HeartRateSummarySchema(CamelModel):
    resting_avg: int | None
    unit: str
    readings: int


class HrvSummarySchema(CamelModel):
    avg: int | None
    unit: str
    readings: int


class LatestValueUnitSchema(CamelModel):
    latest: int | float | None
    unit: str


class BloodPressureSummarySchema(CamelModel):
    readings: int


class AvgValueUnitSchema(CamelModel):
    avg: int | None
    unit: str


class VitalsSummaryResponse(CamelModel):
    period_days: int
    generated_at: JsDatetime
    steps: StepsSummarySchema
    activity_minutes: ActivityMinutesSummarySchema
    active_zone_minutes: ActiveZoneMinutesSummarySchema
    heart_rate: HeartRateSummarySchema
    hrv: HrvSummarySchema
    vo2_max: LatestValueUnitSchema
    blood_pressure: BloodPressureSummarySchema
    oxygen_saturation: AvgValueUnitSchema
    weight: LatestValueUnitSchema
    total_records: int
