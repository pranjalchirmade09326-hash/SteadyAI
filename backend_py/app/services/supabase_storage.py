from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

import httpx

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_MIME_EXTENSION_MAP: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/heic": "heic",
}


@dataclass(frozen=True, slots=True)
class UploadNutritionImageResult:
    storage_path: str
    storage_url: str
    mime_type: str


def extension_from_mime_type(mime_type: str) -> str:
    """Resolve safe file extension from image MIME type."""
    return _MIME_EXTENSION_MAP.get(mime_type.lower(), "bin")


async def upload_nutrition_image(
    *,
    user_id: uuid.UUID,
    entry_id: uuid.UUID,
    content: bytes,
    mime_type: str,
    settings: Settings,
    http_client: httpx.AsyncClient,
) -> UploadNutritionImageResult:
    """Upload a meal image object to Supabase Storage REST API."""
    base_url = settings.supabase_url.strip().rstrip("/")
    service_key = settings.supabase_service_role_key.strip()
    bucket = settings.supabase_storage_bucket.strip().strip("/")
    if not base_url or not service_key or not bucket:
        raise AppError(500, "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for image upload")

    ext = extension_from_mime_type(mime_type)
    object_name = f"{user_id}/{entry_id}/{uuid.uuid4()}.{ext}"
    upload_url = f"{base_url}/storage/v1/object/{bucket}/{object_name}"

    response = await http_client.post(
        upload_url,
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": mime_type,
            "x-upsert": "false",
        },
        content=content,
        timeout=30.0,
    )
    if response.status_code < 200 or response.status_code >= 300:
        logger.warning("Supabase storage upload failed (%s): %s", response.status_code, response.text[:300])
        raise AppError(502, f"Supabase storage upload failed: {response.status_code}")

    return UploadNutritionImageResult(
        storage_path=object_name,
        storage_url=f"{base_url}/storage/v1/object/public/{bucket}/{object_name}",
        mime_type=mime_type,
    )
