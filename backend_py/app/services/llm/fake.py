from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.services.llm.types import LlmError, LlmProviderName


@dataclass(slots=True)
class RecordedLlmCall:
    """Captured invocation recorded by FakeLlmAdapter for assertions."""

    prompt: str
    system_prompt: str | None
    model: str | None
    timeout_s: float | None
    temperature: float | None
    max_output_tokens: int | None
    json_mode: bool


class FakeLlmAdapter:
    """Test-only LLM adapter returning canned text, scripted outputs, or raising errors."""

    provider: LlmProviderName = "fake"

    def __init__(
        self,
        *,
        responses: list[str | Exception] | None = None,
        default_response: str | None = None,
        handler: Callable[[RecordedLlmCall], str] | None = None,
    ) -> None:
        self._responses: list[str | Exception] = list(responses) if responses is not None else []
        self._default_response = default_response
        self._handler = handler
        self.calls: list[RecordedLlmCall] = []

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
        call = RecordedLlmCall(
            prompt=prompt,
            system_prompt=system_prompt,
            model=model,
            timeout_s=timeout_s,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            json_mode=json_mode,
        )
        self.calls.append(call)

        if self._responses:
            item = self._responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        if self._handler is not None:
            return self._handler(call)

        if self._default_response is not None:
            return self._default_response

        raise LlmError("LLM provider is not configured: fake")
