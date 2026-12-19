from __future__ import annotations

import math
from typing import Any

import httpx

from app.services.llm.types import LlmError, LlmProviderName

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


def clamp_temperature(value: float | None) -> float:
    """Clamp sampling temperature to [0.0, 1.0], defaulting to 0.2."""
    if value is None or math.isnan(value):
        return 0.2
    return min(max(value, 0.0), 1.0)


def resolve_timeout_s(timeout_s: float | None, fallback_ms: int) -> float:
    """Resolve per-call timeout in seconds, falling back when invalid or non-positive."""
    if timeout_s is not None and math.isfinite(timeout_s) and timeout_s > 0:
        return timeout_s
    return max(fallback_ms, 1) / 1000.0


def _timeout_ms(timeout_s: float) -> int:
    return round(timeout_s * 1000)


def _require_client(http_client: httpx.AsyncClient | None) -> httpx.AsyncClient:
    if http_client is None:
        raise LlmError("Shared HTTP client is not initialized")
    return http_client


def _extract_openai_content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    return content
    return ""


def _extract_gemini_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates")
    if isinstance(candidates, list) and candidates:
        first = candidates[0]
        if isinstance(first, dict):
            content = first.get("content")
            if isinstance(content, dict):
                parts = content.get("parts")
                if isinstance(parts, list) and parts and isinstance(parts[0], dict):
                    text = parts[0].get("text")
                    if isinstance(text, str):
                        return text
    return ""


class GeminiAdapter:
    """Google Gemini HTTP adapter sending the API key via x-goog-api-key header."""

    provider: LlmProviderName = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        default_timeout_ms: int,
        http_client: httpx.AsyncClient | None,
    ) -> None:
        self._api_key = api_key
        self._default_model = default_model
        self._default_timeout_ms = default_timeout_ms
        self._http_client = http_client

    async def generate_text(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        client = _require_client(self._http_client)
        chosen_model = model or self._default_model
        eff_timeout_s = resolve_timeout_s(timeout_s, self._default_timeout_ms)
        combined_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        generation_config: dict[str, Any] = {
            "temperature": clamp_temperature(temperature),
            "maxOutputTokens": max_output_tokens if max_output_tokens is not None else 512,
        }
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        try:
            response = await client.post(
                f"{GEMINI_API_BASE}/{chosen_model}:generateContent",
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": self._api_key,
                },
                json={
                    "contents": [{"role": "user", "parts": [{"text": combined_prompt}]}],
                    "generationConfig": generation_config,
                },
                timeout=eff_timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise LlmError(f"Gemini request timed out after {_timeout_ms(eff_timeout_s)}ms") from exc
        except httpx.HTTPError as exc:
            raise LlmError(f"Gemini request failed: {exc}") from exc

        if not response.is_success:
            raise LlmError(f"Gemini request failed: {response.status_code} {response.text}")

        raw = response.json()
        return _extract_gemini_text(raw if isinstance(raw, dict) else {})


class _OpenAiCompatibleAdapter:
    """Shared implementation for OpenAI and Groq chat-completions HTTP APIs."""

    provider: LlmProviderName
    _display_name: str
    _url: str

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        default_timeout_ms: int,
        http_client: httpx.AsyncClient | None,
    ) -> None:
        self._api_key = api_key
        self._default_model = default_model
        self._default_timeout_ms = default_timeout_ms
        self._http_client = http_client

    async def generate_text(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        client = _require_client(self._http_client)
        chosen_model = model or self._default_model
        eff_timeout_s = resolve_timeout_s(timeout_s, self._default_timeout_ms)
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "temperature": clamp_temperature(temperature),
            "max_tokens": max_output_tokens if max_output_tokens is not None else 512,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        try:
            response = await client.post(
                self._url,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._api_key}",
                },
                json=payload,
                timeout=eff_timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise LlmError(f"{self._display_name} request timed out after {_timeout_ms(eff_timeout_s)}ms") from exc
        except httpx.HTTPError as exc:
            raise LlmError(f"{self._display_name} request failed: {exc}") from exc

        if not response.is_success:
            raise LlmError(f"{self._display_name} request failed: {response.status_code} {response.text}")

        raw = response.json()
        return _extract_openai_content(raw if isinstance(raw, dict) else {})


class OpenAiAdapter(_OpenAiCompatibleAdapter):
    """OpenAI chat completions HTTP adapter."""

    provider: LlmProviderName = "openai"
    _display_name = "OpenAI"
    _url = OPENAI_CHAT_URL


class GroqAdapter(_OpenAiCompatibleAdapter):
    """Groq OpenAI-compatible chat completions HTTP adapter."""

    provider: LlmProviderName = "groq"
    _display_name = "Groq"
    _url = GROQ_CHAT_URL
