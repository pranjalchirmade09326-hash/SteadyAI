from __future__ import annotations

import json
import logging
import uuid
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models.user import UserApiKeys
from app.services.llm.adapters import GeminiAdapter, GroqAdapter, OpenAiAdapter
from app.services.llm.fake import FakeLlmAdapter
from app.services.llm.types import LlmError, LlmProviderAdapter, LlmProviderName
from app.services.user_api_keys import decrypt_api_key

logger = logging.getLogger(__name__)
TModel = TypeVar("TModel", bound=BaseModel)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object tolerantly from raw LLM output (handles surrounding text/fences)."""
    trimmed = raw_text.strip()
    try:
        parsed = json.loads(trimmed)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        start = trimmed.find("{")
        end = trimmed.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(trimmed[start : end + 1])
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError as exc:
                raise LlmError("Response is not valid JSON") from exc
        raise LlmError("Response is not valid JSON") from None


class LlmClient:
    """Unified async LLM client with ordered provider fallback and Pydantic JSON validation."""

    def __init__(
        self,
        *,
        default_provider: LlmProviderName,
        default_timeout_ms: int,
        adapters: list[LlmProviderAdapter],
    ) -> None:
        self._default_provider = default_provider
        self._default_timeout_ms = default_timeout_ms
        self._adapters: dict[LlmProviderName, LlmProviderAdapter] = {a.provider: a for a in adapters}
        self._order: list[LlmProviderName] = [a.provider for a in adapters]

    @property
    def configured_providers(self) -> list[LlmProviderName]:
        return list(self._order)

    def _attempt_order(self, preferred: LlmProviderName | None) -> list[LlmProviderName]:
        target = preferred or self._default_provider
        order: list[LlmProviderName] = []
        if target in self._adapters:
            order.append(target)
        for name in self._order:
            if name not in order:
                order.append(name)
        return order

    async def generate_text(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        provider: LlmProviderName | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        target = provider or self._default_provider
        attempt_order = self._attempt_order(provider)
        if not attempt_order:
            raise LlmError(f"LLM provider is not configured: {target}")

        eff_timeout = timeout_s if timeout_s is not None else max(self._default_timeout_ms, 1) / 1000.0
        last_error: LlmError | None = None
        for idx, name in enumerate(attempt_order):
            adapter = self._adapters[name]
            chosen_model = model if idx == 0 else None
            try:
                return await adapter.generate_text(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    model=chosen_model,
                    timeout_s=eff_timeout,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    json_mode=json_mode,
                )
            except LlmError as exc:
                last_error = exc
                logger.warning("LLM provider %s failed (%s); attempting fallback if configured", name, exc)

        assert last_error is not None
        raise last_error

    async def generate_object(
        self,
        *,
        prompt: str,
        schema: type[TModel],
        system_prompt: str | None = None,
        provider: LlmProviderName | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> TModel:
        raw = await self.generate_text(
            prompt=prompt,
            system_prompt=system_prompt,
            provider=provider,
            model=model,
            timeout_s=timeout_s,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            json_mode=True,
        )
        data = extract_json_object(raw)
        try:
            return schema.model_validate(data)
        except ValidationError as exc:
            raise LlmError(f"LLM JSON output failed schema validation: {exc.error_count()} error(s)") from exc


def create_llm_client_from_settings(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None,
    gemini_api_key: str | None = None,
    openai_api_key: str | None = None,
    groq_api_key: str | None = None,
    default_provider: LlmProviderName | None = None,
    fake_adapter: FakeLlmAdapter | None = None,
) -> LlmClient:
    """Build an LlmClient using settings, optional key overrides, and the shared httpx.AsyncClient."""
    if settings.llm_provider == "fake":
        if settings.app_env != "test":
            raise ValueError("LLM_PROVIDER='fake' is only allowed when APP_ENV='test'")
        return LlmClient(
            default_provider="fake",
            default_timeout_ms=settings.llm_timeout_ms,
            adapters=[fake_adapter if fake_adapter is not None else FakeLlmAdapter()],
        )

    eff_keys: dict[LlmProviderName, str] = {
        "gemini": (gemini_api_key if gemini_api_key is not None else settings.gemini_api_key).strip(),
        "openai": (openai_api_key if openai_api_key is not None else settings.openai_api_key).strip(),
        "groq": (groq_api_key if groq_api_key is not None else settings.groq_api_key).strip(),
    }
    primary = default_provider if default_provider is not None else settings.llm_provider

    ordered_names: list[LlmProviderName] = []
    for candidate in (primary, "gemini", "openai", "groq"):
        if candidate not in ordered_names and eff_keys.get(candidate):
            ordered_names.append(candidate)

    adapters: list[LlmProviderAdapter] = []
    for name in ordered_names:
        if name == "gemini":
            adapters.append(
                GeminiAdapter(
                    api_key=eff_keys["gemini"],
                    default_model=settings.gemini_model,
                    default_timeout_ms=settings.llm_timeout_ms,
                    http_client=http_client,
                )
            )
        elif name == "openai":
            adapters.append(
                OpenAiAdapter(
                    api_key=eff_keys["openai"],
                    default_model=settings.openai_model,
                    default_timeout_ms=settings.llm_timeout_ms,
                    http_client=http_client,
                )
            )
        elif name == "groq":
            adapters.append(
                GroqAdapter(
                    api_key=eff_keys["groq"],
                    default_model=settings.groq_model,
                    default_timeout_ms=settings.llm_timeout_ms,
                    http_client=http_client,
                )
            )

    return LlmClient(
        default_provider=primary,
        default_timeout_ms=settings.llm_timeout_ms,
        adapters=adapters,
    )


def _safe_decrypt_user_key(ciphertext: str | None, provider: str, settings: Settings) -> str | None:
    if not ciphertext:
        return None
    try:
        decrypted = decrypt_api_key(ciphertext, settings).strip()
        return decrypted or None
    except AppError:
        # Legacy Node stored plaintext keys; never crash requests or log key material (DIVERGENCES #35).
        logger.warning("Stored user %s API key could not be decrypted; falling back to server key", provider)
        return None


async def create_llm_client_for_user(
    db: AsyncSession | None,
    *,
    user_id: str | None,
    settings: Settings,
    http_client: httpx.AsyncClient | None,
    fake_adapter: FakeLlmAdapter | None = None,
) -> LlmClient:
    """Resolve Fernet-decrypted per-user API keys with safe fallback to server settings."""
    if settings.llm_provider == "fake":
        return create_llm_client_from_settings(
            settings,
            http_client=http_client,
            fake_adapter=fake_adapter,
        )

    user_gemini: str | None = None
    user_groq: str | None = None
    if db is not None and user_id:
        try:
            uid = uuid.UUID(user_id)
        except ValueError:
            uid = None
        if uid is not None:
            row = await db.scalar(select(UserApiKeys).where(UserApiKeys.user_id == uid).limit(1))
            if row is not None:
                user_gemini = _safe_decrypt_user_key(row.gemini_api_key, "gemini", settings)
                user_groq = _safe_decrypt_user_key(row.groq_api_key, "groq", settings)

    # Strict BYOK (DIVERGENCES #38): if any user key decrypts cleanly, never include server keys.
    if user_gemini is not None or user_groq is not None:
        if settings.llm_provider == "gemini" and user_gemini is not None:
            preferred: LlmProviderName = "gemini"
        elif settings.llm_provider == "groq" and user_groq is not None:
            preferred = "groq"
        else:
            preferred = "gemini" if user_gemini is not None else "groq"
        return create_llm_client_from_settings(
            settings,
            http_client=http_client,
            gemini_api_key=user_gemini or "",
            openai_api_key="",
            groq_api_key=user_groq or "",
            default_provider=preferred,
        )

    return create_llm_client_from_settings(
        settings,
        http_client=http_client,
        gemini_api_key=settings.gemini_api_key,
        openai_api_key=settings.openai_api_key,
        groq_api_key=settings.groq_api_key,
    )
