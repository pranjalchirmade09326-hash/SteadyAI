from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer
from pydantic.alias_generators import to_camel


def serialize_js_number(value: Decimal | float) -> int | float:
    """Serialize Decimal/float as JSON number matching JS Number(x)."""
    fval = float(value)
    if math.isfinite(fval) and fval.is_integer():
        return int(fval)
    return fval


JsNumber = Annotated[
    Decimal | float,
    PlainSerializer(serialize_js_number, return_type=int | float, when_used="json"),
]


def format_js_iso(value: datetime) -> str:
    """Format a UTC or naive-UTC datetime identically to JS Date.prototype.toISOString()."""
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return aware.isoformat(timespec="milliseconds").replace("+00:00", "Z")


JsDatetime = Annotated[
    datetime,
    PlainSerializer(format_js_iso, return_type=str, when_used="json"),
]


class CamelModel(BaseModel):
    """Base schema serializing fields as camelCase by default."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
    )


class HealthStatusResponse(CamelModel):
    """Health check response payload."""

    status: str


class RootStatusResponse(CamelModel):
    """Root status response payload."""

    status: str
    message: str
