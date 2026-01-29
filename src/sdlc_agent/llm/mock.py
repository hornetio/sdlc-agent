from __future__ import annotations

from .base import LLMClient, LLMResponse


class MockLLMClient(LLMClient):
    def __init__(self, fixed_text: str = "OK") -> None:
        self._fixed_text = fixed_text

    def generate(self, prompt: str) -> LLMResponse:
        _ = prompt
        return LLMResponse(text=self._fixed_text)
