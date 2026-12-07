from __future__ import annotations

from app.schemas.common import CamelModel, JsDatetime


class SaveApiKeysRequest(CamelModel):
    """Partial update payload to store or clear user-supplied API keys."""

    gemini_api_key: str | None = None
    groq_api_key: str | None = None


class ApiKeysStatusResponse(CamelModel):
    """Masked API key status payload matching src/routes/user-api-keys.ts."""

    has_gemini_key: bool
    has_groq_key: bool
    gemini_api_key_masked: str | None = None
    groq_api_key_masked: str | None = None
    updated_at: JsDatetime | None = None


class SaveApiKeysResponse(CamelModel):
    """Success response returned by POST /api/user/api-keys."""

    success: bool
