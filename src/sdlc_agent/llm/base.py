from __future__ import annotations

from dataclasses import dataclass


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMResponse:
    text: str


class LLMClient:
    def generate(self, prompt: str) -> LLMResponse:
        raise NotImplementedError
