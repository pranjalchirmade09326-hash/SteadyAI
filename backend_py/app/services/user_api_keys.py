from __future__ import annotations

import uuid
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models.base import utcnow
from app.models.user import User, UserApiKeys
from app.schemas.user_api_keys import ApiKeysStatusResponse, SaveApiKeysRequest, SaveApiKeysResponse


def _require_fernet(settings: Settings) -> Fernet:
    raw_key = settings.api_key_encryption_key.strip()
    if not raw_key:
        raise AppError(503, "API key encryption is not configured on the server")
    try:
        return Fernet(raw_key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise AppError(500, "Invalid server API key encryption configuration") from exc


def encrypt_api_key(plaintext: str, settings: Settings) -> str:
    """Encrypt a plaintext API key using Fernet."""
    fernet = _require_fernet(settings)
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_api_key(ciphertext: str, settings: Settings) -> str:
    """Decrypt a Fernet-encrypted API key."""
    fernet = _require_fernet(settings)
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise AppError(500, "Failed to decrypt stored API key") from exc


def mask_api_key_suffix(plaintext: str) -> str:
    """Mask an API key showing at most its 4-character suffix for display."""
    if len(plaintext) <= 8:
        return "•" * 8
    return f"{'•' * min(12, len(plaintext) - 4)}{plaintext[-4:]}"


async def get_user_api_keys_status(
    db: AsyncSession,
    *,
    user_id: str,
    settings: Settings,
) -> ApiKeysStatusResponse:
    """Fetch user's encrypted API keys and return masked suffixes only."""
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise AppError(404, "User not found") from exc

    row = await db.scalar(select(UserApiKeys).where(UserApiKeys.user_id == uid).limit(1))
    if row is None:
        return ApiKeysStatusResponse(
            has_gemini_key=False,
            has_groq_key=False,
            gemini_api_key_masked=None,
            groq_api_key_masked=None,
            updated_at=None,
        )

    gemini_masked: str | None = None
    groq_masked: str | None = None
    if row.gemini_api_key:
        gemini_masked = mask_api_key_suffix(decrypt_api_key(row.gemini_api_key, settings))
    if row.groq_api_key:
        groq_masked = mask_api_key_suffix(decrypt_api_key(row.groq_api_key, settings))

    return ApiKeysStatusResponse(
        has_gemini_key=bool(row.gemini_api_key),
        has_groq_key=bool(row.groq_api_key),
        gemini_api_key_masked=gemini_masked,
        groq_api_key_masked=groq_masked,
        updated_at=row.updated_at,
    )


async def save_user_api_keys(
    db: AsyncSession,
    *,
    user_id: str,
    payload: SaveApiKeysRequest,
    settings: Settings,
) -> SaveApiKeysResponse:
    """Encrypt and upsert provided user API keys; blank values clear the corresponding column."""
    _require_fernet(settings)

    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise AppError(404, "User not found") from exc

    user_exists = await db.scalar(select(User.id).where(User.id == uid).limit(1))
    if user_exists is None:
        raise AppError(404, "User not found")

    now = utcnow()
    insert_values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "user_id": uid,
        "created_at": now,
        "updated_at": now,
    }
    update_fields: dict[str, Any] = {"updatedAt": now.replace(tzinfo=None)}

    if "gemini_api_key" in payload.model_fields_set:
        cleaned_gemini = payload.gemini_api_key.strip() if isinstance(payload.gemini_api_key, str) else ""
        enc_gemini = encrypt_api_key(cleaned_gemini, settings) if cleaned_gemini else None
        insert_values["gemini_api_key"] = enc_gemini
        update_fields["geminiApiKey"] = enc_gemini

    if "groq_api_key" in payload.model_fields_set:
        cleaned_groq = payload.groq_api_key.strip() if isinstance(payload.groq_api_key, str) else ""
        enc_groq = encrypt_api_key(cleaned_groq, settings) if cleaned_groq else None
        insert_values["groq_api_key"] = enc_groq
        update_fields["groqApiKey"] = enc_groq

    stmt = (
        pg_insert(UserApiKeys)
        .values(**insert_values)
        .on_conflict_do_update(index_elements=["userId"], set_=update_fields)
    )
    await db.execute(stmt)
    await db.commit()
    return SaveApiKeysResponse(success=True)
