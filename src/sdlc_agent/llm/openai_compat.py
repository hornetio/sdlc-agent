from __future__ import annotations

from dataclasses import dataclass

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
