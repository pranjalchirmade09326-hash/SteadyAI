from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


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
