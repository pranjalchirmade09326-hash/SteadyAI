from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer
from pydantic.alias_generators import to_camel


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
