from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from langchain_openai import ChatOpenAI

from .base import LLMClient, LLMError, LLMResponse


@dataclass(frozen=True)
class OpenAICompatConfig:
    api_key: str
    base_url: str
    model: str
    temperature: float = 0.2


class OpenAICompatClient(LLMClient):
    """
    Universal client for OpenAI-compatible chat endpoints via LangChain.
    Works with OpenRouter, Together, self-hosted gateways, etc.
    """

    def __init__(self, cfg: OpenAICompatConfig) -> None:
        if not cfg.api_key:
            raise LLMError("LLM_API_KEY is required")
        if not cfg.base_url:
            raise LLMError("LLM_BASE_URL is required")
        if not cfg.model:
            raise LLMError("LLM_MODEL is required")

        self._llm = ChatOpenAI(
            api_key=cfg.api_key,  # type: ignore[arg-type]
            base_url=cfg.base_url,
            model=cfg.model,
            temperature=cfg.temperature,
        )

    def generate(self, prompt: str) -> LLMResponse:
        try:
            resp = self._llm.invoke(prompt)
        except Exception as e:  # noqa: BLE001
            err_text = str(e)

            failed = _extract_failed_generation(err_text)
            if failed:
                return LLMResponse(text=failed)

            if "Error code: 429" in err_text:
                return LLMResponse(
                    text=(
                        "LLM временно недоступна (429 rate limit). "
                        "Повторите позже или смените модель."
                    )
                )

            raise LLMError(f"LLM call failed: {e}") from e

        text = getattr(resp, "content", "")
        if not isinstance(text, str):
            text = str(text)

        return LLMResponse(text=text.strip())


def _extract_failed_generation(err_text: str) -> str | None:
    """
    Best-effort: в строке ошибки может быть JSON с полем error.failed_generation.
    Возвращаем failed_generation как "ответ модели".
    """
    start = err_text.find("{")
    end = err_text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None

    blob = err_text[start : end + 1]
    try:
        data: dict[str, Any] = json.loads(blob)
    except Exception:  # noqa: BLE001
        return None

    err = data.get("error")
    if not isinstance(err, dict):
        return None

    failed = err.get("failed_generation")
    if isinstance(failed, str) and failed.strip():
        return failed.strip()

    return None
