from __future__ import annotations

from typing import Literal, Protocol

LlmProviderName = Literal["gemini", "openai", "groq", "fake"]


class LlmError(Exception):
    """Raised when an LLM provider call fails, times out, or is unconfigured."""


class LlmProviderAdapter(Protocol):
    """Protocol implemented by all HTTP and test-double LLM provider adapters."""

    provider: LlmProviderName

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
    ) -> str: ...
